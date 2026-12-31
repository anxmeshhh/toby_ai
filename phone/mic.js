// Runs next to the microphone: makes 16,000 numbers a second out of whatever the phone gives, and hands them over every 0.1 seconds.
registerProcessor('mic', class extends AudioWorkletProcessor {
  constructor() { super(); this.out = new Int16Array(1600); this.n = this.at = this.sum = this.count = this.last = 0; }
  process([input]) {
    for (const s of input[0] || []) {
      this.sum += s; this.count++; this.at++;
      while (this.at >= sampleRate / 16000) {
        this.at -= sampleRate / 16000;
        if (this.count) this.last = this.sum / this.count;  // the average, so high sounds don't turn into noise
        this.sum = this.count = 0;
        this.out[this.n++] = Math.max(-1, Math.min(1, this.last)) * 32767;
        if (this.n === 1600) { this.port.postMessage(this.out.slice().buffer); this.n = 0; }
      }
    }
    return true;
  }
});
