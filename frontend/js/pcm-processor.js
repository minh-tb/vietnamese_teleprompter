// Integrate each source sample's overlap with the output window. Integer
// phase units avoid cumulative timing drift at fractional ratios like 441:160.
class MonoPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(256);
    this.index = this.phase = this.sum = 0;
    this.sr = sampleRate;
    this.scale = 32768 / sampleRate;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    const sr = this.sr, scale = this.scale;
    for (let i = 0; i < channel.length; i++) {
      const sample = channel[i];
      let remaining = 16000;
      while (remaining > 0) {
        const gap = sr - this.phase;
        const weight = remaining < gap ? remaining : gap;
        this.sum += weight * sample;
        this.phase += weight;
        remaining -= weight;
        if (this.phase === sr) {
          const pcm = Math.round(this.sum * scale);
          this.frame[this.index++] = pcm < -32768 ? -32768 : pcm > 32767 ? 32767 : pcm;
          this.sum = this.phase = 0;
          if (this.index === 256) {
            const buffer = this.frame.buffer;
            this.port.postMessage(buffer, [buffer]);
            this.frame = new Int16Array(256);
            this.index = 0;
          }
        }
      }
    }
    return true;
  }
}

registerProcessor('mono-pcm', MonoPCM);
