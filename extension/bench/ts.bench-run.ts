// TypeScript fast-path latency benchmarks (node/V8, same engine as Chrome) -> docs/benchmarks_ts.json
import { it } from 'vitest'
import { writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import os from 'node:os'
import { loadStrategy } from '../src/core/basic'
import { dealerDistribution } from '../src/core/dealer'
import { evaluateActions } from '../src/core/ev'
import { perfectPairs, twentyOnePlusThree } from '../src/core/sidebets'
import { ShoeTracker, ev } from '../src/core/tracker'
import { decideFast, solveL3 } from '../src/core/engine'
import { roundEV } from '../src/core/houseedge'

const stats = (a: number[]) => { const s = [...a].sort((x, y) => x - y); const q = (p: number) => s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]!; return { n: s.length, p50: q(50), p95: q(95), p99: q(99), mean: s.reduce((x, y) => x + y, 0) / s.length } }
const timeit = (fn: () => void, n = 300, warm = 20) => { for (let i = 0; i < warm; i++) fn(); const o: number[] = []; for (let i = 0; i < n; i++) { const t = performance.now(); fn(); o.push(performance.now() - t) } return stats(o) }
const c10 = [32, 32, 32, 32, 32, 32, 32, 32, 32, 128]

it('benchmarks', () => {
  const bs = loadStrategy('8D-S17-DAS-3:2'), R = bs.rules
  const res: Record<string, unknown> = { machine: { node: process.version, cpus: os.cpus().length, model: os.cpus()[0]?.model } }
  const t0 = performance.now(); dealerDistribution(c10, 6, false, true); res.cold_first_dealer_call_ms = performance.now() - t0
  const t1 = performance.now(); twentyOnePlusThree(new Int16Array(52).fill(8)); res.cold_first_21p3_call_ms_includes_table_build = performance.now() - t1
  res.dealer_distribution_ms = timeit(() => dealerDistribution(c10, 6, false, true), 2000)
  const hands: [number[], number][] = [[[10, 6], 10], [[10, 2], 4], [[5, 6], 6], [[9, 7], 1], [[1, 7], 2]]
  const run = (depth: number) => () => { for (const [h, u] of hands) { const c = c10.slice(); c[u - 1]!--; for (const v of h) c[v - 1]!--; evaluateActions(R, h, u, c, { depth }) } }
  res.ev_solver_5_hands_depth3_ms = timeit(run(3), 60, 5)
  res.ev_solver_5_hands_depth8_ms = timeit(run(8), 20, 2)
  const inp = { hand: [10, 6], up: 10, counts10: c10.map((x, i) => x - (i === 9 ? 2 : i === 5 ? 1 : 0)), shoeId: '', roundId: 0, stateVersion: 0, tc: 1, first: true, canDouble: true, canSplit: false, canSurrender: false, shoeReliability: 'VALIDATED' }
  res.level1_2_decideFast_ms = timeit(() => decideFast(bs, inp), 20000)
  res.level3_solveL3_budget40_ms = timeit(() => solveL3(bs, inp, 40), 200, 10)
  const fresh = new Int16Array(52).fill(8)
  res.sidebet_perfect_pairs_ms = timeit(() => perfectPairs(fresh), 3000)
  res.sidebet_21p3_ms = timeit(() => twentyOnePlusThree(fresh), 300)
  const tr = new ShoeTracker({ decks: 8, penetration: 0.5, freshStart: true, sessionId: 'B' }); let k = 0
  res.shoe_update_per_card_ms = timeit(() => { const i = k++; if (i % 380 === 0) tr.submit(ev('NEW_SHOE')); tr.submit(ev('CARD', { rank: (i * 7) % 13, suit: (i * 3) % 4, roundId: i, seat: 0, slot: 0 })) }, 20000, 100)
  res.tracker_snapshot_ms = timeit(() => tr.snapshot(), 3000)
  const t2 = performance.now(); roundEV(R, c10, 2); res.round_ev_depth2_ms_single_run = performance.now() - t2
  const t3 = performance.now(); roundEV(R, c10, 3); res.round_ev_depth3_ms_single_run = performance.now() - t3
  writeFileSync(resolve(__dirname, '../../docs/benchmarks_ts.json'), JSON.stringify(res, null, 1))
  console.log(JSON.stringify(res, null, 1))
}, 600000)
