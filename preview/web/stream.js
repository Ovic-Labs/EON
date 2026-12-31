// Live audio is scoped to this tab. The server makes every observation decision.
export class Windows {
  constructor(rate) {
    this.rate = rate;
    this.buffer = new Float32Array(2 * rate);
    this.length = 0;
    this.generation = 0;
    this.missed = 0;
    this.skipped = 0;
    this.sent = 0;
    this.next = null;
    this.previous = null;
  }
  push({ start, samples }, consume) {
    if (this.next !== null && start !== this.next) {
      // Never rewind the capture clock or submit a repeated transfer.
      if (start < this.next) return;
      this.generation++;
      this.missed += Math.max(0, start - this.next);
      this.length = 0;
      this.previous = null;
    }
    this.next = start + samples.length;
    let offset = 0;
    while (offset < samples.length) {
      const n = Math.min(
        this.buffer.length - this.length,
        samples.length - offset,
      );
      this.buffer.set(samples.subarray(offset, offset + n), this.length);
      this.length += n;
      offset += n;
      if (this.length === this.buffer.length) {
        const frame = start + offset - this.length;
        const us = Math.round((frame * 1e6) / this.rate);
        if (consume(this.buffer, us)) this.sent++;
        else {
          this.generation++;
          this.skipped++;
          this.previous = null;
        }
        this.buffer.copyWithin(0, this.rate);
        this.length = this.rate;
      }
    }
  }
  observe(reply) {
    const obs = reply.estimate.modalities.audio.evidence[0];
    const usable =
      obs?.status === "SUCCESS" &&
      obs.prediction &&
      reply.media.audio.acoustics.trailing_voice_ms >= 200;
    const previous = this.previous;
    const current = usable
      ? {
          label: obs.prediction.label_id,
          us: obs.timestamp_us,
          id: reply.id,
          config: reply.config_sha256,
        }
      : null;
    this.previous = current;
    if (!current)
      return {
        state: obs?.reason || "Insufficient recent speech",
        label: null,
      };
    if (
      !previous ||
      previous.us + 1000000 !== current.us ||
      previous.config !== current.config
    )
      return { state: "Awaiting another voiced window", label: null };
    const stable = previous.label === current.label;
    return {
      state: stable ? "Consistent experimental cue" : "Changing cues",
      label: stable ? current.label : null,
      references: [previous.id, current.id],
    };
  }
  clear() {
    this.generation++;
    this.buffer.fill(0);
    this.previous = null;
    this.length = 0;
  }
}
