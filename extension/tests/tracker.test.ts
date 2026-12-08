import { describe, expect, it } from 'vitest'
import { ShoeTracker, ev } from '../src/core/tracker'

const mk = (fresh = true) => new ShoeTracker({ decks: 8, penetration: 0.5, freshStart: fresh, sessionId: 'T' })
const card = (t: ShoeTracker, rank: number, suit: number, o: { round?: number; seat?: number; slot?: number; conf?: number } = {}) =>
  t.submit(ev('CARD', { rank, suit, roundId: o.round ?? 1, seat: o.seat ?? 0, slot: o.slot ?? 0, confidence: o.conf ?? 1, provenance: 'test' }))
const sig = (t: ShoeTracker, kind: string, ts = 0) => t.submit(ev('SIGNAL', { ts, payload: { kind } }))
function deal(t: ShoeTracker, n: number) {
  for (let i = 0; i < n; i++) { const id = (i * 7) % 52; card(t, id >> 2, id & 3, { round: Math.floor(i / 5), seat: i % 5, slot: 100 + i }) }
}
// each call uses unique slots; with 8 decks any 208 cards from a 52-cycle never exceeds 8 copies
const dealCycle = (t: ShoeTracker, n: number) => { for (let i = 0; i < n; i++) { const id = i % 52; card(t, id >> 2, id & 3, { round: i, seat: 0, slot: 0 }) } }

describe('shoe tracker', () => {
  it('fresh composition is 416 cards, 8 of each', () => {
    const t = mk(); const s = t.snapshot()
    expect(s.remaining).toBe(416); expect(Array.from(s.composition).every((x) => x === 8)).toBe(true)
    expect(s.rankCounts.every((x) => x === 32)).toBe(true); expect(s.suitCounts.every((x) => x === 104)).toBe(true)
  })
  it('a card visible for 500 frames counts once; identical cards in other slots count twice', () => {
    const t = mk(); for (let i = 0; i < 500; i++) card(t, 12, 1, { slot: 0 })
    expect(t.snapshot().observed).toBe(1)
    card(t, 12, 1, { seat: 1, slot: 0 }); expect(t.shoe.counts[12 * 4 + 1]).toBe(6)
  })
  it('the 9th copy invalidates tracking', () => {
    const t = mk(); for (let i = 0; i < 9; i++) card(t, 0, 0, { seat: i })
    expect(t.state).toBe('TRACKING_INVALID'); expect(t.reliability().level).toBe('INVALID')
  })
  it('208 cards do NOT reset the shoe', () => {
    const t = mk(); dealCycle(t, 208)
    expect(t.snapshot().observed).toBe(208); expect(t.state).toBe('CUT_CARD_APPROACHING'); expect(t.archive.length).toBe(0)
  })
  it('dealer change / round collection are not shoe changes', () => {
    const t = mk(); deal(t, 100)
    const id = t.shoe.shoeId; sig(t, 'dealer_change'); sig(t, 'round_collect'); t.submit(ev('ROUND_END'))
    expect(t.state).toBe('SHOE_ACTIVE'); expect(t.shoe.shoeId).toBe(id)
  })
  it('a single false shuffle signal is cancelled by continuing cards', () => {
    const t = mk(); dealCycle(t, 150); const id = t.shoe.shoeId
    sig(t, 'shuffle_animation'); expect(t.state).toBe('SHUFFLE_SUSPECTED')
    card(t, 4, 0, { round: 999, slot: 0, seat: 3 })
    expect(['SHOE_ACTIVE', 'CUT_CARD_APPROACHING']).toContain(t.state); expect(t.shoe.shoeId).toBe(id)
  })
  it('two concordant signals + loaded shoe + card => automatic new shoe', () => {
    const t = mk(); dealCycle(t, 210); const old = t.shoe.shoeId
    sig(t, 'shuffle_animation', 1); sig(t, 'tray_merge', 2); expect(t.state).toBe('SHUFFLE_IN_PROGRESS')
    sig(t, 'shoe_loaded', 3); expect(t.state).toBe('SHOE_CHANGE_PENDING')
    card(t, 6, 3, { round: 500, slot: 0 })
    expect(t.shoe.shoeId).not.toBe(old); expect(t.snapshot().observed).toBe(1); expect(t.archive.length).toBe(1); expect(t.state).toBe('SHOE_ACTIVE')
  })
  it('early shuffle needs manual confirmation and buffers cards', () => {
    const t = mk(); deal(t, 20); const old = t.shoe.shoeId
    sig(t, 'shuffle_animation', 1); sig(t, 'tray_merge', 2); sig(t, 'shoe_loaded', 3)
    card(t, 6, 3, { round: 500, slot: 0 })
    expect(t.shoe.shoeId).toBe(old); expect(t.snapshot().pendingCards).toBe(1)
    t.submit(ev('NEW_SHOE')); expect(t.shoe.shoeId).not.toBe(old); expect(t.snapshot().observed).toBe(1)
  })
  it('new shoe archives, resets counts, penetration and running count', () => {
    const t = mk(); deal(t, 120); const old = t.shoe.shoeId
    t.submit(ev('NEW_SHOE')); const s = t.snapshot()
    expect(s.shoeId).not.toBe(old); expect(s.observed).toBe(0); expect(s.archivedShoes).toBe(1)
    expect(Array.from(s.composition).every((x) => x === 8)).toBe(true)
    expect(s.counts.hi_lo!.running).toBe(0); expect(s.penetration).toBe(0)
  })
  it('undo reset restores the previous shoe and re-applies later cards', () => {
    const t = mk(); deal(t, 120); const old = t.shoe.shoeId; const before = t.shoe.counts.slice()
    t.submit(ev('NEW_SHOE')); card(t, 1, 1, { round: 800, slot: 0 }); t.submit(ev('UNDO_RESET'))
    expect(t.shoe.shoeId).toBe(old); expect(t.archive.length).toBe(0)
    before[1 * 4 + 1]!--; expect(Array.from(t.shoe.counts)).toEqual(Array.from(before))
  })
  it('mid-shoe start is INDETERMINATE until estimate / new shoe', () => {
    const t = mk(false); card(t, 8, 0)
    expect(t.state).toBe('SHOE_UNKNOWN'); expect(t.snapshot().reliability.level).toBe('INDETERMINATE')
    t.submit(ev('SET_DEALT', { payload: { n: 90 } })); expect(t.snapshot().reliability.level).toBe('ESTIMATED')
    t.submit(ev('NEW_SHOE')); card(t, 8, 0, { round: 2 }); expect(t.snapshot().reliability.level).toBe('VALIDATED')
  })
  it('missed cards and low-confidence readings degrade reliability', () => {
    const t = mk(); deal(t, 40); expect(t.snapshot().reliability.level).toBe('VALIDATED')
    t.submit(ev('MARK_UNKNOWN', { payload: { n: 2 } })); expect(t.snapshot().reliability.level).toBe('ESTIMATED')
    expect(t.snapshot().counts.hi_lo!.rc_std).toBeGreaterThan(0)
    t.submit(ev('MARK_UNKNOWN', { payload: { n: 10 } })); expect(t.snapshot().reliability.level).toBe('DEGRADED')
    const u = mk(); card(u, 5, 0, { conf: 0.5 }); expect(u.snapshot().reliability.level).toBe('ESTIMATED')
  })
  it('corrections recompute composition and counts; void removes a card', () => {
    const t = mk(); card(t, 4, 0, { slot: 0 }); card(t, 12, 3, { seat: 1, slot: 0 })
    expect(t.snapshot().counts.hi_lo!.running).toBe(0)
    t.submit(ev('CORRECT', { payload: { target: 0, rank: 6, suit: 0 } }))
    expect(t.shoe.counts[4 * 4]).toBe(8); expect(t.shoe.counts[6 * 4]).toBe(7); expect(t.snapshot().counts.hi_lo!.running).toBe(-1)
    t.submit(ev('VOID', { payload: { target: 1 } })); expect(t.snapshot().observed).toBe(1)
  })
  it('shoe ids are deterministic across replay', () => {
    const t = mk(); deal(t, 30); t.submit(ev('NEW_SHOE')); const id = t.shoe.shoeId; t.rebuild(); expect(t.shoe.shoeId).toBe(id)
  })
})

describe('round-structure audit', () => {
  it('detects silently missed cards at round end and degrades reliability', () => {
    const t = mk()
    card(t, 5, 0, { round: 1, seat: 0, slot: 0 }); card(t, 9, 1, { round: 1, seat: 0, slot: 2 })
    card(t, 3, 2, { round: 1, seat: -1, slot: 0 })
    card(t, 7, 3, { round: 1, seat: 1, slot: 0 }); card(t, 2, 1, { round: 1, seat: 1, slot: 1 })
    expect(t.snapshot().reliability.level).toBe('VALIDATED')
    t.submit(ev('ROUND_END', { roundId: 1 }))
    const s = t.snapshot()
    expect(s.autoUnknown).toBe(2); expect(s.unknownDealt).toBe(2); expect(s.reliability.level).toBe('ESTIMATED')
    t.submit(ev('ROUND_END', { roundId: 1 })); expect(t.snapshot().unknownDealt).toBe(2)
  })
  it('complete rounds are not flagged', () => {
    const t = mk()
    card(t, 1, 0, { round: 1, seat: 0, slot: 0 }); card(t, 2, 1, { round: 1, seat: 0, slot: 1 })
    card(t, 4, 2, { round: 1, seat: -1, slot: 0 }); card(t, 6, 3, { round: 1, seat: -1, slot: 1 })
    t.submit(ev('ROUND_END', { roundId: 1 })); expect(t.snapshot().unknownDealt).toBe(0)
  })
})

// ---------------------------------------------------------------- compaction (bounded memory)
function lcg(seed: number) { let a = seed >>> 0; return () => { a = (Math.imul(a, 1664525) + 1013904223) >>> 0; return a / 4294967296 } }
function playShoes(t: ShoeTracker, n: number, seed = 0, perShoe = 230): void {
  const rnd = lcg(seed + 1)
  for (let k = 0; k < n; k++) {
    const ids = Array.from({ length: 416 }, (_, i) => i % 52)
    for (let i = ids.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [ids[i], ids[j]] = [ids[j]!, ids[i]!] }
    if (k || t.shoe.cards.length) for (const kind of ['shuffle_animation', 'tray_merge', 'shoe_loaded']) sig(t, kind)
    for (let i = 0; i < perShoe; i++) {
      const c = ids[i]!, rid = k * 1000 + Math.floor(i / 4)
      t.submit(ev('CARD', { roundId: rid, seat: (i % 4) - 1, slot: Math.floor(i / 4) % 6, rank: c >> 2, suit: c & 3 }))
      if (i % 4 === 3) t.submit(ev('ROUND_END', { roundId: rid }))
    }
  }
}
const key = (t: ShoeTracker) => { const s = t.snapshot(); return JSON.stringify([s.shoeId, s.state, Array.from(s.composition), s.observed, s.reliability.level, s.counts.hi_lo!.running, s.unknownDealt]) }

describe('compaction', () => {
  it('preserves state, bounds the journal, and rebuilds identically from the anchor', () => {
    const t = mk(); playShoes(t, 12); const full = t.journal.length; const dumped: unknown[] = []
    const before = key(t)
    const removed = t.compact(2, (e) => dumped.push(...e))
    expect(removed).toBeGreaterThan(0); expect(dumped.length).toBe(removed); expect(t.journal.length).toBeLessThan(full / 2)
    expect(t.archive.length).toBe(2); expect(key(t)).toBe(before)
    t.rebuild(); expect(key(t)).toBe(before)
  })
  it('corrections and undo still work after compaction; ids stay unique', () => {
    const t = mk(); playShoes(t, 8); t.compact(2)
    const cards = t.journal.filter((e) => e.type === 'CARD'); const target = cards[cards.length - 3]!
    const before = t.shoe.counts.slice(); const lastId = t.journal[t.journal.length - 1]!.id
    t.submit(ev('CORRECT', { payload: { target: target.id, rank: (target.rank + 1) % 13, suit: target.suit } }))
    expect(t.shoe.counts[target.rank * 4 + target.suit]).toBe(before[target.rank * 4 + target.suit]! + 1)
    expect(t.journal[t.journal.length - 1]!.id).toBe(lastId + 1)
    const cur = t.shoe.shoeId; t.submit(ev('NEW_SHOE')); expect(t.shoe.shoeId).not.toBe(cur)
    t.submit(ev('UNDO_RESET')); expect(t.shoe.shoeId).toBe(cur)
  })
  it('heap is flat over a long session with periodic compaction', () => {
    const gc = (globalThis as unknown as { gc?: () => void }).gc
    const t = mk(); const sizes: number[] = []
    for (let chunk = 0; chunk < 8; chunk++) { playShoes(t, 10, chunk); t.compact(2); gc?.(); sizes.push((globalThis as unknown as { process: { memoryUsage(): { heapUsed: number } } }).process.memoryUsage().heapUsed) }
    if (gc) expect(Math.max(...sizes.slice(3))).toBeLessThan(1.35 * sizes[3]!)
    expect(t.journal.length).toBeLessThan(2000); expect(t.archive.length).toBeLessThanOrEqual(2)
  })
})
