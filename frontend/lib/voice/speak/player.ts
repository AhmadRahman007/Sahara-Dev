// FILE: frontend/lib/voice/speak/player.ts | SAHARA READ-ALOUD: PLAY GENERATED AUDIO PIECES ONE AFTER ANOTHER

export class PcmPlayer {
  private ctx: AudioContext | null = null;
  private next = 0;
  private sources: AudioBufferSourceNode[] = [];
  private stopped = false;

  constructor(private sampleRate: number) {}

  /** Queue a piece; it starts as soon as the previous one ends. Returns when it has finished playing. */
  play(samples: Float32Array): Promise<void> {
    if (this.stopped) return Promise.resolve();
    this.ctx ??= new AudioContext({ sampleRate: this.sampleRate });
    const ctx = this.ctx;
    const buf = ctx.createBuffer(1, samples.length, this.sampleRate);
    buf.copyToChannel(new Float32Array(samples), 0);
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(ctx.destination);
    const at = Math.max(ctx.currentTime + 0.05, this.next);
    src.start(at);
    this.next = at + buf.duration;
    this.sources.push(src);
    return new Promise((resolve) => { src.onended = () => resolve(); });
  }

  stop(): void {
    this.stopped = true;
    for (const s of this.sources) { try { s.stop(); } catch { /* already ended */ } }
    this.sources = [];
    void this.ctx?.close();
    this.ctx = null;
  }
}
