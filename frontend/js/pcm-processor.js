// Integrate each source sample's overlap with the output window. Integer
// phase units avoid cumulative timing drift at fractional ratios like 441:160.
class MonoPCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(256);
    this.index = this.phase = this.sum = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (let i = 0; i < channel.length; i++) {
      let remaining = 16000;
      while (remaining > 0) {
        const weight = Math.min(remaining, sampleRate - this.phase);
        this.sum += weight * channel[i];
        this.phase += weight;
        remaining -= weight;
        if (this.phase === sampleRate) {
          const pcm = Math.round(this.sum / sampleRate * 32768);
          this.frame[this.index++] = Math.max(-32768, Math.min(32767, pcm));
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
