// One socket per presentation. Ignore old PCM responses while waiting for a
// control acknowledgement so a delayed transcript can never undo a seek.
export class SpeechClient {
  constructor(onAlignment, onLatency, onError) {
    this.onAlignment = onAlignment;
    this.onLatency = onLatency;
    this.onError = onError;
    this.generation = 0;
    this.framesSent = 0;
  }

  get captureStatus() {
    return {
      label: this.track?.label || 'Unnamed microphone',
      state: this.context?.state ?? 'closed',
      framesSent: this.framesSent
    };
  }

  connect(text) {
    this.close();
    const {protocol, host} = window.location;
    const ws = this.ws = new WebSocket((protocol === 'https:' ? 'wss:' : 'ws:') + '//' + host + '/ws/speech');
    this.pending = 0;
    this.queue = [];
    this._fatalError = false;
    ws.onopen = () => {
      this.control('init_script', {text});
      for (const args of this.queue) this.control(...args);
      this.queue = [];
      const ping = () => {
        if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({type:'ping', t0:performance.now()}));
      };
      ping();
      this.pinger = setInterval(ping, 2000);
    };
    ws.onmessage = event => {
      const msg = JSON.parse(event.data);
      if (msg.type === 'pong') this.onLatency(performance.now() - msg.t0);
      if (msg.type === 'error') {
        this.pending = 0;
        this._fatalError = true;
        this.onError(msg.message);
      }
      if (msg.type === 'alignment') {
        this._fatalError = false;
        if (msg.ack) this.pending = Math.max(0, this.pending - 1);
        if (!this.pending) this.onAlignment(msg);
      }
    };
    ws.onclose = event => {
      const suppress = this._fatalError && event?.code === 1011;
      this.close();
      if (!suppress) this.onError('Voice link disconnected. Reopen the prompter or use Manual.');
    };
  }

  control(type, data = {}) {
    if (this.ws?.readyState === WebSocket.CONNECTING) {
      this.queue.push([type, data]);
    } else if (this.ws?.readyState === WebSocket.OPEN) {
      this.pending++;
      this.ws.send(JSON.stringify({type, ...data}));
    }
  }

  async listen(deviceId, isPlaying, options = {}) {
    if (!this.ws || this.ws.readyState >= WebSocket.CLOSING) {
      throw new Error('Reopen the prompter to reconnect voice tracking.');
    }
    return this.capture(deviceId, data => {
      if (isPlaying() && !this.pending && this.ws?.readyState === WebSocket.OPEN &&
          this.ws.bufferedAmount < 8192) {
        this.ws.send(data);
        this.framesSent++;
      }
    }, options);
  }

  // Both Studio and Voice Follow use the same muted worklet. Only listen()
  // forwards a frame to the local speech server.
  async capture(deviceId, onFrame, options = {}) {
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) {
      throw new Error('Use localhost or HTTPS for microphone access.');
    }
    this.release();
    const generation = this.generation;
    const context = this.context = new AudioContext({ latencyHint: 'interactive' });
    context.onstatechange = () => {
      if (generation === this.generation && context.state === 'suspended') {
        context.resume().catch(() => {});
      }
    };
    try {
      await context.resume();
      if (generation !== this.generation) return;
      const raw = Boolean(options.rawMic);
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: !raw,
          autoGainControl: !raw,
          ...(deviceId ? {deviceId: {exact:deviceId}} : {})
        },
        video: false
      });
      if (generation !== this.generation) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      this.stream = stream;
      this.track = stream.getAudioTracks()[0];
      this.track.onended = () => this.onError('Microphone disconnected.');
      await context.audioWorklet.addModule(new URL('./pcm-processor.js', import.meta.url));
      if (generation !== this.generation) return;
      const processor = this.processor = new AudioWorkletNode(context, 'mono-pcm', {
        channelCount: 1, channelCountMode: 'explicit',
        numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [1]
      });
      processor.onprocessorerror = () => this.onError('Microphone processing stopped. Try again.');
      processor.port.onmessage = ({data}) => {
        if (generation === this.generation) onFrame(data);
      };
      // Retain the full graph and keep the worklet pulled by a silent output.
      this.source = context.createMediaStreamSource(stream);
      this.sink = context.createGain();
      this.sink.gain.value = 0;
      this.source.connect(processor);
      processor.connect(this.sink);
      this.sink.connect(context.destination);
      await context.resume();
    } catch (err) {
      if (generation === this.generation) this.release();
      throw err;
    }
  }

  release() {
    this.generation++;
    this.source?.disconnect();
    if (this.processor) {
      this.processor.onprocessorerror = null;
      this.processor.port.onmessage = null;
      this.processor.port.close();
      this.processor.disconnect();
    }
    this.sink?.disconnect();
    this.source = this.processor = this.sink = null;
    if (this.track) this.track.onended = null;
    this.stream?.getTracks().forEach(track => track.stop());
    if (this.context) this.context.onstatechange = null;
    this.context?.close()?.catch?.(() => {});
    this.track = this.stream = this.context = null;
    this.framesSent = 0;
  }

  close() {
    this.release();
    clearInterval(this.pinger);
    if (this.ws) {
      this.ws.onopen = this.ws.onmessage = this.ws.onclose = null;
      this.ws.close();
      this.ws = null;
    }
  }
}
