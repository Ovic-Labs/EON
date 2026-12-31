// Transfer ~50 ms of mono PCM per message. Bound unacknowledged blocks, including when the main thread stalls.
class Recorder extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.size = Math.ceil(sampleRate / 20);
    this.limit = options.processorOptions?.live ? 4 : 16;
    this.ready = this.limit;
    this.used = 0;
    this.samples = new Float32Array(this.size);
    this.port.onmessage = () => {
      this.ready = Math.min(this.limit, this.ready + 1);
    };
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel || !this.ready) {
      this.used = 0;
      return true;
    }
    let i = 0;
    while (i < channel.length && this.ready) {
      if (!this.used) this.start = currentFrame + i;
      const n = Math.min(channel.length - i, this.size - this.used);
      this.samples.set(channel.subarray(i, i + n), this.used);
      i += n;
      this.used += n;
      if (this.used === this.size) {
        this.port.postMessage({ samples: this.samples, start: this.start }, [
          this.samples.buffer,
        ]);
        this.ready--;
        this.samples = new Float32Array(this.size);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor("recorder", Recorder);
