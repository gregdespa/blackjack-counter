/// <reference lib="webworker" />
/**
 * Compute worker. Every job carries the tracker `version` it was computed for. The main thread posts
 * {kind:'version'} on every state change; a job whose version is no longer current is abandoned
 * (checked between solver depth iterations, and inside the solver via `cancel`).
 */
import { loadStrategy, type BasicStrategy } from '../core/basic'
import { solveL3 } from '../core/engine'
import { perfectPairs, twentyOnePlusThree } from '../core/sidebets'
import type { DecisionInput } from '../core/engine'

let latest = 0
const strategies = new Map<string, BasicStrategy>()
const strat = (p: string): BasicStrategy => { let s = strategies.get(p); if (!s) { s = loadStrategy(p); strategies.set(p, s) } return s }
const yieldLoop = (): Promise<void> => new Promise((r) => { const c = new MessageChannel(); c.port1.onmessage = () => r(); c.port2.postMessage(0) })

type Msg =
  | { kind: 'version'; version: number }
  | { kind: 'decide'; id: number; version: number; profile: string; input: DecisionInput; budgetMs: number }
  | { kind: 'sidebets'; id: number; version: number; counts: Int16Array }
  | { kind: 'warmup'; profile: string }

const queue: Msg[] = []
let busy = false

self.onmessage = (e: MessageEvent<Msg>) => {
  const m = e.data
  if (m.kind === 'version') { latest = m.version; return }
  if (m.kind === 'warmup') { const s = strat(m.profile); solveL3(s, { hand: [10, 6], up: 10, counts10: [32, 32, 32, 32, 32, 32, 32, 32, 32, 128], shoeId: '', roundId: 0, stateVersion: 0, tc: 0, first: true, canDouble: true, canSplit: false, canSurrender: false, shoeReliability: 'VALIDATED' }, 30); twentyOnePlusThree(new Int16Array(52).fill(8)); return }
  queue.push(m); void pump()
}

async function pump(): Promise<void> {
  if (busy) return
  busy = true
  while (queue.length) {
    const m = queue.shift()!
    if (m.kind === 'version' || m.kind === 'warmup') continue
    if (m.version !== latest) { (self as DedicatedWorkerGlobalScope).postMessage({ kind: 'cancelled', id: m.id, version: m.version }); continue }
    await yieldLoop() // lets a pending {version} message land before we start
    if (m.version !== latest) { (self as DedicatedWorkerGlobalScope).postMessage({ kind: 'cancelled', id: m.id, version: m.version }); continue }
    const t0 = performance.now()
    try {
      if (m.kind === 'decide') {
        const r = solveL3(strat(m.profile), m.input, m.budgetMs, () => m.version !== latest)
        post({ kind: 'decision', id: m.id, version: m.version, result: r, ms: performance.now() - t0 })
      } else if (m.kind === 'sidebets') {
        const a = performance.now(); const pp = perfectPairs(m.counts); const t1 = performance.now(); const t3 = twentyOnePlusThree(m.counts)
        post({ kind: 'sidebets', id: m.id, version: m.version, pp, t3, ms: performance.now() - t0, msPP: t1 - a, ms21: performance.now() - t1 })
      }
    } catch (err) {
      // never swallow: the main thread logs it (a cancelled job is NOT an error, an exception is)
      post({ kind: 'error', id: m.id, version: m.version, error: String(err) })
    }
  }
  busy = false
}
function post(x: unknown): void { (self as DedicatedWorkerGlobalScope).postMessage(x) }
