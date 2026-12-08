/// <reference lib="webworker" />
/**
 * Background worker for long computations (composition-dependent round EV for stake sizing).
 * It runs on its own thread so it can NEVER delay the latency-critical worker; the main thread
 * terminates it outright as soon as the state it was computing for becomes obsolete.
 */
import { loadStrategy } from '../core/basic'
import { roundEV } from '../core/houseedge'

self.onmessage = (e: MessageEvent<{ kind: 'edge'; id: number; profile: string; counts10: number[]; depth: number }>) => {
  const m = e.data
  const t0 = performance.now()
  try {
    const ev = roundEV(loadStrategy(m.profile).rules, m.counts10, m.depth)
    ;(self as DedicatedWorkerGlobalScope).postMessage({ kind: 'edge', id: m.id, ev, ms: performance.now() - t0 })
  } catch (err) {
    ;(self as DedicatedWorkerGlobalScope).postMessage({ kind: 'error', id: m.id, error: String(err) })
  }
}
