/** Monotonic timing + percentile stats over bounded ring buffers (no unbounded growth over long sessions). */
export class Ring {
  private buf: Float64Array
  private n = 0
  private i = 0
  constructor(readonly cap = 600) { this.buf = new Float64Array(cap) }
  push(v: number): void { this.buf[this.i] = v; this.i = (this.i + 1) % this.cap; if (this.n < this.cap) this.n++ }
  get count(): number { return this.n }
  pct(q: number): number | null {
    if (!this.n) return null
    const a = Array.from(this.buf.slice(0, this.n)).sort((x, y) => x - y)
    return a[Math.min(a.length - 1, Math.floor((q / 100) * a.length))]!
  }
  stats() { return { n: this.n, p50: this.pct(50), p95: this.pct(95), p99: this.pct(99) } }
}

export type Stage = 'tracking' | 'fast' | 'l3' | 'sidebets' | 'total' | 'render' | 'firstAnswer'
export class PerfBook {
  readonly rings: Record<Stage, Ring> = { tracking: new Ring(), fast: new Ring(), l3: new Ring(), sidebets: new Ring(), total: new Ring(), render: new Ring(), firstAnswer: new Ring() }
  fps = 0
  private frames = 0
  private last = performance.now()
  rec(s: Stage, ms: number): void { this.rings[s].push(ms) }
  tick(): void { this.frames++; const now = performance.now(); if (now - this.last >= 1000) { this.fps = (this.frames * 1000) / (now - this.last); this.frames = 0; this.last = now } }
  snapshot() { return Object.fromEntries((Object.keys(this.rings) as Stage[]).map((k) => [k, this.rings[k].stats()])) as Record<Stage, ReturnType<Ring['stats']>> }
}

export function memoryMB(): number | null {
  const m = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory
  return m ? m.usedJSHeapSize / 1048576 : null
}
export const hasWebGPU = (): boolean => typeof navigator !== 'undefined' && 'gpu' in navigator
