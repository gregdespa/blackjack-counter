/** Event-sourced shoe tracker + shoe-change state machine (TypeScript port of shoe_tracker/tracker.py). */
import { allSystems } from './counting'
import { assessShoe } from './reliability'

export type EType =
  | 'SESSION_START' | 'CARD' | 'ROUND_START' | 'ROUND_END' | 'SIGNAL' | 'SHUFFLE_START' | 'SHUFFLE_END' | 'NEW_SHOE'
  | 'CANCEL_SHUFFLE' | 'UNDO_RESET' | 'MARK_UNKNOWN' | 'SET_DEALT' | 'CORRECT' | 'VOID' | 'RESUME'

export interface BJEvent {
  id: number; type: EType; ts: number; shoeId: string; roundId: number; seat: number; slot: number
  rank: number; suit: number; confidence: number; provenance: string; stateVersion: number
  payload: Record<string, number | string>
}
export const ev = (type: EType, p: Partial<BJEvent> = {}): BJEvent => ({
  id: -1, type, ts: 0, shoeId: '', roundId: 0, seat: -1, slot: -1, rank: -1, suit: -1, confidence: 1,
  provenance: 'manual', stateVersion: 0, payload: {}, ...p,
})

export type ShoeState =
  | 'SHOE_UNKNOWN' | 'SHOE_INITIALIZING' | 'SHOE_ACTIVE' | 'CUT_CARD_APPROACHING' | 'SHUFFLE_SUSPECTED'
  | 'SHUFFLE_IN_PROGRESS' | 'SHOE_CHANGE_PENDING' | 'NEW_SHOE_CONFIRMED' | 'TRACKING_INVALID'

const SHUFFLE_KINDS = new Set(['shuffle_animation', 'tray_merge', 'long_pause', 'shoe_loaded', 'manual'])
const IGNORED_KINDS = new Set(['dealer_change', 'round_collect'])

interface ShoeRecord {
  shoeId: string; counts: Int16Array; origin: 'full' | 'partial'; cards: number[]; slots: Map<string, number>
  unknown: number; assumedDealtBefore: number | null; lowConf: number; cutSeen: boolean
  autoUnknown: number; audited: Set<number>; seq: number; lastState: string
}

export interface TrackerOpts {
  decks: number; penetration: number; cutMargin?: number; minAutoPen?: number; suspectTimeout?: number
  minConfidence?: number; freshStart?: boolean; sessionId?: string
}

export class ShoeTracker {
  journal: BJEvent[] = []
  private nextId = 0        // monotonic: ids stay unique after old events are compacted away
  private baseRecord: ShoeRecord | null = null   // anchor shoe a rebuild restarts from (set by compact)
  version = 0
  state: ShoeState = 'SHOE_UNKNOWN'
  shoe!: ShoeRecord
  archive: ShoeRecord[] = []
  warnings: string[] = []   // bounded to the last 50 (see warn())
  private prevState: ShoeState = 'SHOE_UNKNOWN'
  private signals = new Map<string, number>()
  private pending: BJEvent[] = []
  private impossible = false
  private doubleCount = 0
  private seq = 0
  private cbi = new Map<number, [number, number]>()
  private resets: ShoeRecord[] = []
  private voided = new Set<number>()
  private corr = new Map<number, [number, number]>()
  private replaying = false
  readonly sessionId: string
  private o: Required<Omit<TrackerOpts, 'sessionId'>>

  constructor(opts: TrackerOpts) {
    this.o = { cutMargin: 0.04, minAutoPen: 0.25, suspectTimeout: 30, minConfidence: 0.9, freshStart: false, ...opts }
    this.sessionId = opts.sessionId ?? Math.random().toString(16).slice(2, 8)
    this.reset()
  }

  private reset(): void {
    this.state = this.o.freshStart ? 'SHOE_INITIALIZING' : 'SHOE_UNKNOWN'
    this.seq = 0
    this.shoe = this.newRecord(this.o.freshStart ? 'full' : 'partial')
    if (this.baseRecord) {
      this.shoe = structuredClone(this.baseRecord)
      this.seq = this.shoe.seq
      this.state = (this.shoe.lastState || 'SHOE_ACTIVE') as ShoeState
    }
    this.prevState = this.state
    this.signals = new Map(); this.pending = []; this.impossible = false; this.doubleCount = 0
    this.archive = []; this.resets = []; this.cbi = new Map(); this.warnings = []
  }

  private newRecord(origin: 'full' | 'partial'): ShoeRecord {
    return { shoeId: `${this.sessionId}-S${String(this.seq).padStart(3, '0')}`, counts: new Int16Array(52).fill(this.o.decks), origin, cards: [], slots: new Map(), unknown: 0, assumedDealtBefore: null, lowConf: 0, cutSeen: false, autoUnknown: 0, audited: new Set(), seq: this.seq, lastState: '' }
  }

  private bump(): void { this.version++ }
  private warn(m: string): void { this.warnings.push(m); if (this.warnings.length > 50) this.warnings.shift() }
  get totalCards(): number { return this.o.decks * 52 }

  submit(e: BJEvent): { applied: boolean; version: number; [k: string]: unknown } {
    e.stateVersion = this.version
    e.shoeId = this.shoe.shoeId
    e.id = this.nextId++
    this.journal.push(e)
    if (!this.replaying && (e.type === 'CORRECT' || e.type === 'VOID' || e.type === 'RESUME' || e.type === 'UNDO_RESET')) {
      this.rebuild()
      return { applied: true, rebuilt: true, version: this.version }
    }
    return { ...this.apply(e), version: this.version }
  }

  /** Recompute the whole state from the journal (used after corrections / undo). */
  rebuild(): void {
    const keepVersion = this.version
    const events = this.journal.slice()
    this.voided = new Set(); this.corr = new Map()
    for (const e of events) {
      if (e.type === 'VOID') this.voided.add(Number(e.payload.target))
      else if (e.type === 'CORRECT') this.corr.set(Number(e.payload.target), [Number(e.payload.rank), Number(e.payload.suit)])
    }
    const v = this.voided, c = this.corr
    this.reset(); this.voided = v; this.corr = c
    this.replaying = true
    for (const e of events) this.apply(e)
    this.replaying = false
    this.version = keepVersion + 1
  }

  private apply(e: BJEvent): { applied: boolean; [k: string]: unknown } {
    switch (e.type) {
      case 'CARD': return this.onCard(e)
      case 'SIGNAL': return this.onSignal(String(e.payload.kind ?? ''), e.ts)
      case 'SHUFFLE_START': this.beginShuffle(e.ts); return { applied: true }
      case 'SHUFFLE_END':
        if (this.state === 'SHUFFLE_IN_PROGRESS' || this.state === 'SHUFFLE_SUSPECTED') { this.signals.set('manual', e.ts); this.state = 'SHOE_CHANGE_PENDING'; this.bump() }
        return { applied: true }
      case 'CANCEL_SHUFFLE': this.cancelShuffle(); return { applied: true }
      case 'NEW_SHOE': this.newShoe(); return { applied: true }
      case 'MARK_UNKNOWN': this.shoe.unknown += Number(e.payload.n ?? 1); this.bump(); return { applied: true }
      case 'SET_DEALT': this.shoe.assumedDealtBefore = Math.max(Number(e.payload.n), 0); this.bump(); return { applied: true }
      case 'RESUME':
        if (this.state === 'TRACKING_INVALID' && !this.shoe.counts.some((x) => x < 0)) { this.impossible = false; this.state = this.shoe.origin === 'partial' ? 'SHOE_UNKNOWN' : 'SHOE_ACTIVE'; this.bump() }
        return { applied: true }
      case 'UNDO_RESET': return this.undoReset()
      case 'ROUND_END': return this.auditRound(e.roundId)
      default: return { applied: false }
    }
  }

  /** Infer silently missed cards from the structure of a finished round (see Python _audit_round). */
  private auditRound(roundId: number): { applied: boolean; missing?: number } {
    const sh = this.shoe
    if (sh.audited.has(roundId) || this.state === 'TRACKING_INVALID') return { applied: false }
    sh.audited.add(roundId)
    const bySeat = new Map<number, number[]>()
    for (const key of sh.slots.keys()) {
      const [rid, seat, slot] = key.split(':').map(Number) as [number, number, number]
      if (rid === roundId) { const a = bySeat.get(seat) ?? []; a.push(slot); bySeat.set(seat, a) }
    }
    let missing = 0
    for (const slots of bySeat.values()) {
      const span = Math.max(...slots) + 1
      missing += Math.max(span - slots.length, 0)
      if (span === 1) missing += 1
    }
    if (missing) { sh.unknown += missing; sh.autoUnknown += missing; this.warn(`round ${roundId}: ${missing} dealt card(s) never observed (marked unknown)`); this.bump() }
    return { applied: true, missing }
  }

  private penState(): ShoeState {
    const pen = this.dealtEstimate() / this.totalCards
    return pen >= this.o.penetration - this.o.cutMargin || this.shoe.cutSeen ? 'CUT_CARD_APPROACHING' : 'SHOE_ACTIVE'
  }
  dealtEstimate(): number { return this.shoe.cards.length + this.shoe.unknown + (this.shoe.assumedDealtBefore ?? 0) }

  private onCard(e0: BJEvent): { applied: boolean; [k: string]: unknown } {
    if (this.voided.has(e0.id)) return { applied: false, voided: true }
    let e = e0
    const c = this.corr.get(e0.id)
    if (c) e = { ...e0, rank: c[0], suit: c[1] }
    if (this.state === 'TRACKING_INVALID') { this.warn('card ignored: tracking invalid'); return { applied: false } }
    if (this.state === 'SHUFFLE_SUSPECTED') this.cancelShuffle()
    else if (this.state === 'SHUFFLE_IN_PROGRESS' || this.state === 'SHOE_CHANGE_PENDING') {
      if (this.autoConfirmOk()) this.newShoe()
      else { this.pending.push(e); return { applied: false, buffered: true } }
    }
    return this.count(e)
  }

  private count(e: BJEvent): { applied: boolean; [k: string]: unknown } {
    const sh = this.shoe
    const key = `${e.roundId}:${e.seat}:${e.slot}`
    if (e.slot >= 0 && sh.slots.has(key)) {
      this.doubleCount++
      const prev = this.cbi.get(sh.slots.get(key)!)
      if (!prev || prev[0] !== e.rank || prev[1] !== e.suit) this.warn(`conflicting reading for slot ${key}; use CORRECT`)
      return { applied: false, duplicate: true }
    }
    const idx = e.rank * 4 + e.suit
    if (sh.counts[idx]! <= 0) {
      this.impossible = true; this.state = 'TRACKING_INVALID'
      this.warn(`no ${e.rank}/${e.suit} left (would go negative)`); this.bump()
      return { applied: false, invalid: true }
    }
    sh.counts[idx]!--
    sh.cards.push(e.id); this.cbi.set(e.id, [e.rank, e.suit])
    if (e.slot >= 0) sh.slots.set(key, e.id)
    if (e.confidence < this.o.minConfidence) sh.lowConf++
    if (this.state === 'NEW_SHOE_CONFIRMED' || this.state === 'SHOE_INITIALIZING') this.state = 'SHOE_ACTIVE'
    if (this.state === 'SHOE_ACTIVE' || this.state === 'CUT_CARD_APPROACHING') this.state = this.penState()
    sh.lastState = this.state
    this.bump()
    return { applied: true }
  }

  private autoConfirmOk(): boolean {
    let distinct = 0
    for (const k of this.signals.keys()) if (SHUFFLE_KINDS.has(k)) distinct++
    return distinct >= 2 && (this.dealtEstimate() / this.totalCards >= this.o.minAutoPen || this.shoe.cutSeen)
  }

  private beginShuffle(ts: number): void {
    const ok: ShoeState[] = ['SHOE_ACTIVE', 'CUT_CARD_APPROACHING', 'SHUFFLE_SUSPECTED', 'SHOE_UNKNOWN', 'SHOE_INITIALIZING', 'NEW_SHOE_CONFIRMED']
    if (!ok.includes(this.state)) return
    if (this.state !== 'SHUFFLE_SUSPECTED') this.prevState = this.state
    this.signals.set('manual', ts); this.state = 'SHUFFLE_IN_PROGRESS'; this.bump()
  }

  private onSignal(kind: string, ts: number): { applied: boolean; [k: string]: unknown } {
    if (kind === '' || IGNORED_KINDS.has(kind)) return { applied: false, ignored: kind }
    if (this.state === 'TRACKING_INVALID') return { applied: false }
    if (kind === 'cut_card_seen') {
      this.shoe.cutSeen = true
      if (this.state === 'SHOE_ACTIVE') this.state = 'CUT_CARD_APPROACHING'
      this.bump(); return { applied: true }
    }
    if (!SHUFFLE_KINDS.has(kind)) return { applied: false, ignored: kind }
    if (this.state === 'SHUFFLE_SUSPECTED' && this.signals.size) {
      if (ts - Math.min(...this.signals.values()) > this.o.suspectTimeout) this.cancelShuffle()
    }
    const startable: ShoeState[] = ['SHOE_ACTIVE', 'CUT_CARD_APPROACHING', 'SHOE_UNKNOWN', 'SHOE_INITIALIZING']
    if (startable.includes(this.state)) {
      this.prevState = this.state; this.signals = new Map([[kind, ts]]); this.state = 'SHUFFLE_SUSPECTED'; this.bump()
    } else if (this.state === 'SHUFFLE_SUSPECTED') {
      this.signals.set(kind, ts)
      let distinct = 0
      for (const k of this.signals.keys()) if (SHUFFLE_KINDS.has(k)) distinct++
      if (distinct >= 2) this.state = 'SHUFFLE_IN_PROGRESS'
      this.bump()
    } else if (this.state === 'SHUFFLE_IN_PROGRESS') {
      this.signals.set(kind, ts)
      if (kind === 'shoe_loaded') this.state = 'SHOE_CHANGE_PENDING'
      this.bump()
    }
    return { applied: true, state: this.state }
  }

  private cancelShuffle(): void {
    if (this.state === 'SHUFFLE_SUSPECTED' || this.state === 'SHUFFLE_IN_PROGRESS' || this.state === 'SHOE_CHANGE_PENDING') {
      this.state = this.prevState; this.signals = new Map()
      const pend = this.pending; this.pending = []
      for (const p of pend) this.count(p)
      this.bump()
    }
  }

  private newShoe(): void {
    this.archive.push(this.shoe); this.resets.push(this.shoe)
    this.seq++
    this.shoe = this.newRecord('full')
    this.state = 'NEW_SHOE_CONFIRMED'
    this.signals = new Map(); this.impossible = false; this.doubleCount = 0
    const pend = this.pending; this.pending = []
    this.version++
    for (const p of pend) this.count(p)
  }

  private undoReset(): { applied: boolean } {
    const old = this.resets.pop()
    if (!old) { this.warn('nothing to undo'); return { applied: false } }
    this.archive = this.archive.filter((a) => a !== old)
    const cur = this.shoe
    this.shoe = old
    this.state = old.cards.length ? this.penState() : this.prevState
    for (const cid of cur.cards) {
      const [r, s] = this.cbi.get(cid)!
      const i = r * 4 + s
      if (this.shoe.counts[i]! <= 0) { this.impossible = true; this.state = 'TRACKING_INVALID'; continue }
      this.shoe.counts[i]!--; this.shoe.cards.push(cid)
    }
    this.bump()
    return { applied: true }
  }

  /**
   * Bound memory in very long sessions: keep the current shoe, the last `keepShoes - 1` archived shoes and ONE extra
   * archived shoe (the anchor) whose final state is the base for rebuilds. Older journal events / card references /
   * shoe records are handed to `sink` (e.g. IndexedDB) and dropped. Returns the number of events dropped.
   */
  compact(keepShoes = 2, sink?: (events: BJEvent[]) => void): number {
    const keepArchived = Math.max(keepShoes - 1, 0)
    if (this.archive.length <= keepArchived + 1) return 0
    const drop = this.archive.length - (keepArchived + 1)
    const anchor = this.archive[drop]!
    const cut = anchor.cards.length ? Math.max(...anchor.cards) + 1 : 0
    const removed = this.journal.filter((e) => e.id < cut)
    if (removed.length) sink?.(removed)
    this.journal = this.journal.filter((e) => e.id >= cut)
    for (const rec of this.archive.slice(0, drop)) for (const cid of rec.cards) this.cbi.delete(cid)
    this.archive = this.archive.slice(drop)
    this.resets = this.resets.filter((r) => this.archive.includes(r))
    this.baseRecord = structuredClone(anchor)
    return removed.length
  }

  reliability() {
    const sh = this.shoe
    return assessShoe({
      state: this.state, origin: sh.origin, observed: sh.cards.length, nUnknown: sh.unknown,
      assumedDealtBefore: sh.assumedDealtBefore, lowConfCards: sh.lowConf, impossible: this.impossible,
      doubleCount: this.doubleCount > 0, totalCards: this.totalCards,
    })
  }

  snapshot() {
    const sh = this.shoe
    const total = this.totalCards
    const dealt = this.dealtEstimate()
    const nUnk = sh.unknown + (sh.assumedDealtBefore ?? 0)
    const rankCounts = new Array<number>(13).fill(0), suitCounts = new Array<number>(4).fill(0)
    for (let r = 0; r < 13; r++) for (let s = 0; s < 4; s++) { rankCounts[r]! += sh.counts[r * 4 + s]!; suitCounts[s]! += sh.counts[r * 4 + s]! }
    const remaining = sh.counts.reduce((a, b) => a + b, 0)
    return {
      shoeId: sh.shoeId, version: this.version, state: this.state, origin: sh.origin, reliability: this.reliability(),
      observed: sh.cards.length, unknownDealt: sh.unknown, autoUnknown: sh.autoUnknown, assumedDealtBefore: sh.assumedDealtBefore,
      dealtEstimate: dealt, remainingEstimate: total - dealt, decksRemaining: (total - dealt) / 52,
      penetration: dealt / total, cutHintCards: Math.round(total * this.o.penetration),
      composition: sh.counts, rankCounts, suitCounts, remaining,
      aces: rankCounts[0]!, tens: rankCounts[9]! + rankCounts[10]! + rankCounts[11]! + rankCounts[12]!,
      counts: allSystems(sh.counts, this.o.decks, nUnk), pendingCards: this.pending.length,
      warnings: this.warnings.slice(-5), archivedShoes: this.archive.length,
    }
  }
}
