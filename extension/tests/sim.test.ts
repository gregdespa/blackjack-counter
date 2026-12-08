import { describe, expect, it } from 'vitest'
import { Table, __truthForValidation, type Action } from '../src/sim/table'
import { loadStrategy } from '../src/core/basic'
import { ShoeTracker, ev } from '../src/core/tracker'

const strat = loadStrategy('8D-S17-DAS-3:2')

describe('simulator', () => {
  it('is deterministic for a seed', () => {
    const run = (seed: number) => {
      const t = new Table(strat.rules, strat, seed); t.configure([{ user: false }])
      const out: number[] = []
      for (let i = 0; i < 300; i++) { t.startRound([{ main: 1, pp: 0, t3: 0 }]); out.push(t.netResult()); t.collect() }
      return out
    }
    expect(run(5)).toEqual(run(5)); expect(run(5)).not.toEqual(run(6))
  })

  it('basic strategy over 400k rounds has a plausible house edge (python: -0.49% +/- 0.05)', () => {
    const t = new Table(strat.rules, strat, 11); t.configure([{ user: false }])
    let sum = 0, sum2 = 0; const N = 400_000
    for (let i = 0; i < N; i++) { t.startRound([{ main: 1, pp: 0, t3: 0 }]); const r = t.netResult(); sum += r; sum2 += r * r; t.collect() }
    const mean = sum / N, se = Math.sqrt(sum2 / N - mean * mean) / Math.sqrt(N)
    expect(Math.abs(mean - -0.0045)).toBeLessThan(4 * se + 0.0008)
  }, 60000)

  it('side bets are paid per rules (aggregate EV near exact -4.10% / -3.70%)', () => {
    const t = new Table(strat.rules, strat, 3); t.configure([{ user: false }])
    let pp = 0, t3 = 0; const N = 300_000
    for (let i = 0; i < N; i++) { t.startRound([{ main: 1, pp: 1, t3: 1 }]); pp += t.seats[0]!.sideResults.pp; t3 += t.seats[0]!.sideResults.t3; t.collect() }
    expect(pp / N).toBeGreaterThan(-0.0410 - 0.04); expect(pp / N).toBeLessThan(-0.0410 + 0.04)
    expect(t3 / N).toBeGreaterThan(-0.0370 - 0.04); expect(t3 / N).toBeLessThan(-0.0370 + 0.04)
  }, 60000)

  it('tracker fed only by face-up cards reproduces the true composition (ground truth hidden from engine)', () => {
    const tr = new ShoeTracker({ decks: 8, penetration: 0.5, freshStart: true, sessionId: 'S' })
    const t = new Table(strat.rules, strat, 9); t.configure([{ user: false }, { user: false }, { user: false }])
    t.hooks.onCard = (c) => { if (!c.missed) tr.submit(ev('CARD', { roundId: c.round, seat: c.seat, slot: c.slot, rank: c.rank, suit: c.suit, provenance: 'simulator' })) }
    t.hooks.onSignal = (k) => tr.submit(ev('SIGNAL', { payload: { kind: k } }))
    for (let i = 0; i < 80; i++) { t.startRound([{ main: 1, pp: 0, t3: 0 }, { main: 1, pp: 0, t3: 0 }, { main: 1, pp: 0, t3: 0 }]); t.collect() }
    const truth = __truthForValidation(t)
    const seen = new Int16Array(52).fill(8)
    for (let i = 0; i < truth.pos; i++) seen[truth.shoe[i]!]!--
    expect(t.shoesPlayed).toBeGreaterThan(1)               // the cut card was crossed during the test...
    expect(tr.archive.length).toBe(t.shoesPlayed - 1)      // ...and every shoe change was detected automatically
    expect(Array.from(tr.shoe.counts)).toEqual(Array.from(seen))
    expect(tr.snapshot().reliability.level).toBe('VALIDATED')
  })

  it('missed cards are NOT silently counted: composition diverges and the divergence is measurable', () => {
    const tr = new ShoeTracker({ decks: 8, penetration: 0.5, freshStart: true, sessionId: 'S' })
    const t = new Table(strat.rules, strat, 9); t.noise.pMiss = 0.05; t.configure([{ user: false }])
    let missed = 0
    t.hooks.onCard = (c) => { if (c.missed) missed++; else tr.submit(ev('CARD', { roundId: c.round, seat: c.seat, slot: c.slot, rank: c.rank, suit: c.suit })) }
    t.hooks.onRoundEnd = (r) => tr.submit(ev('ROUND_END', { roundId: r }))
    for (let i = 0; i < 30; i++) { t.startRound([{ main: 1, pp: 0, t3: 0 }]); t.collect() }
    expect(missed).toBeGreaterThan(0)
    // the round-structure audit infers the silently missed cards (gaps in slot sequence) => reliability is NOT VALIDATED
    expect(tr.snapshot().unknownDealt).toBeGreaterThan(0); expect(tr.snapshot().reliability.level).not.toBe('VALIDATED')
    // every drawn card is shown at some point, so seen + missed == dealt exactly
    expect(tr.snapshot().observed + missed).toBe(t.cardsDealt)
  })

  it('user seats wait for decisions; legal actions follow the rules', () => {
    const t = new Table(strat.rules, strat, 21); t.configure([{ user: true }])
    let guard = 0
    while (guard++ < 200) {
      t.startRound([{ main: 1, pp: 0, t3: 0 }])
      if (t.phase === 'PLAYER') {
        expect(t.active).not.toBeNull()
        const L = t.legal(0, 0); expect(L).toContain('STAND'); expect(L).toContain('HIT')
        t.act('HIT' as Action)
        while (t.phase === 'PLAYER') t.act('STAND')
      }
      expect(t.phase).toBe('SETTLED'); t.collect()
    }
  })

  it('shuffle emits shoe-change signals only at the cut card', () => {
    const t = new Table(strat.rules, strat, 4); t.configure([{ user: false }])
    const sig: string[] = []; t.hooks.onSignal = (k) => sig.push(k)
    let rounds = 0
    while (sig.length === 0 && rounds < 200) { t.startRound([{ main: 1, pp: 0, t3: 0 }]); t.collect(); rounds++ }
    expect(sig).toEqual(['shuffle_animation', 'tray_merge', 'shoe_loaded']); expect(rounds).toBeGreaterThan(20)
  })
})
