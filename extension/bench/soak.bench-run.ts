// Node soak: simulator + tracker + fast decisions for many rounds; heap sampled after forced GC (needs --expose-gc).
import { it } from 'vitest'
import { writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { loadStrategy } from '../src/core/basic'
import { Table, handTotal } from '../src/sim/table'
import { ShoeTracker, ev } from '../src/core/tracker'
import { decideFast } from '../src/core/engine'
import { valueCounts10 } from '../src/core/cards'
import { PerfBook } from '../src/ui/perf'

const gc = (): void => { (globalThis as unknown as { gc?: () => void }).gc?.() }
const heap = (): number => { gc(); return process.memoryUsage().heapUsed / 1048576 }

it('soak', () => {
  const ROUNDS = Number(process.env.SOAK_ROUNDS ?? 400000), EVERY = ROUNDS / 10
  const bs = loadStrategy('8D-S17-DAS-3:2'), t = new Table(bs.rules, bs, 5); t.configure([{ user: true }, { user: false }, { user: false }])
  const tr = new ShoeTracker({ decks: 8, penetration: 0.5, freshStart: true, sessionId: 'SOAK' }); const perf = new PerfBook()
  t.hooks.onCard = (c) => { if (!c.missed) tr.submit(ev('CARD', { roundId: c.round, seat: c.seat, slot: c.slot, rank: c.rank, suit: c.suit })) }
  t.hooks.onSignal = (k) => tr.submit(ev('SIGNAL', { payload: { kind: k } }))
  const COMPACT = process.env.SOAK_COMPACT === '1'
  const base = heap(); const samples: { rounds: number; heap_mb: number; journal: number }[] = []; const t0 = Date.now()
  for (let r = 1; r <= ROUNDS; r++) {
    t.startRound([{ main: 1, pp: 1, t3: 1 }, { main: 1, pp: 0, t3: 0 }, { main: 1, pp: 0, t3: 0 }])
    while (t.phase === 'PLAYER' && t.active) {
      const h = t.seats[t.active.seat]!.hands[t.active.hand]!, snap = tr.snapshot(), L = t.legal(t.active.seat, t.active.hand)
      const vals = h.cards.map((c) => [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10][c >> 2]!)
      const d = decideFast(bs, { hand: vals, up: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10][t.dealer[0]! >> 2]!, counts10: valueCounts10(tr.shoe.counts), shoeId: snap.shoeId, roundId: t.round, stateVersion: snap.version, tc: snap.counts.hi_lo!.true, first: h.cards.length === 2, canDouble: L.includes('DOUBLE'), canSplit: L.includes('SPLIT'), canSurrender: L.includes('SURRENDER'), shoeReliability: snap.reliability.level })
      perf.rec('fast', d.ms); void handTotal
      t.act((L.includes(d.action as never) ? d.action : 'STAND') as never)
    }
    t.collect()
    if (COMPACT && r % 5000 === 0) tr.compact(3)
    if (r % EVERY === 0) samples.push({ rounds: r, heap_mb: heap(), journal: tr.journal.length })
  }
  const journal = tr.journal.length
  // slope of heap vs ROUNDS over the second half of the run (excludes warm-up); 3 seats => ~11 events per round
  const half = samples.slice(Math.floor(samples.length / 2))
  const xs = half.map((s) => s.rounds * 11), ys = half.map((s) => s.heap_mb)
  const n = xs.length, mx = xs.reduce((a, b) => a + b) / n, my = ys.reduce((a, b) => a + b) / n
  const slope = xs.reduce((a, x, i) => a + (x - mx) * (ys[i]! - my), 0) / xs.reduce((a, x) => a + (x - mx) ** 2, 0)
  const res = { compaction: COMPACT, rounds: ROUNDS, final_journal_events: journal, archived_shoes: tr.archive.length, seconds: (Date.now() - t0) / 1000, heap_baseline_mb: base, heap_final_mb: samples[samples.length - 1]!.heap_mb, mb_per_million_events_second_half: slope * 1e6, perf_ring_capacity_respected: perf.rings.fast.count <= perf.rings.fast.cap, samples }
  writeFileSync(resolve(__dirname, `../../docs/soak_ts${COMPACT ? '_compacted' : ''}.json`), JSON.stringify(res, null, 1)); console.log(JSON.stringify({ ...res, samples: undefined }, null, 1))
}, 3600000)
