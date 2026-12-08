/**
 * Interactive, deterministic blackjack table (virtual money only).
 * The shoe is a private field: analysis code only ever sees face-up cards through `onCard`.
 */
import { RANK_VALUE } from '../core/cards'
import { SUIT_COLOR } from '../core/cards'
import type { Rules } from '../core/rules'
import { BasicStrategy } from '../core/basic'
import { PP_PAYS, T3_PAYS } from '../core/sidebets'

export type Action = 'HIT' | 'STAND' | 'DOUBLE' | 'SPLIT' | 'SURRENDER'
export interface Hand { cards: number[]; stake: number; fromSplit: boolean; splitAces: boolean; done: boolean; surrendered: boolean; result?: number; outcome?: string }
export interface SeatBets { main: number; pp: number; t3: number }
export interface SeatState { user: boolean; bets: SeatBets; hands: Hand[]; sideResults: { pp: number; t3: number; ins: number }; natural: boolean }
export type Phase = 'IDLE' | 'PLAYER' | 'SETTLED'

export interface NoiseCfg { pRank: number; pSuit: number; pMiss: number; pDouble: number; emitShuffleSignals: boolean }
export const NO_NOISE: NoiseCfg = { pRank: 0, pSuit: 0, pMiss: 0, pDouble: 0, emitShuffleSignals: true }

export interface CardEmit { round: number; seat: number; slot: number; rank: number; suit: number; truthRank: number; truthSuit: number; missed: boolean }
export interface TableHooks {
  onCard?: (c: CardEmit) => void
  onSignal?: (kind: string) => void
  onRoundEnd?: (round: number) => void
}

export function mulberry32(seed: number): () => number {
  let a = seed >>> 0
  return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}

const val = (c: number): number => RANK_VALUE[c >> 2]!
export function handTotal(cards: number[]): { total: number; soft: boolean; hard: number } {
  const hard = cards.reduce((a, c) => a + val(c), 0)
  const soft = cards.some((c) => val(c) === 1) && hard + 10 <= 21
  return { total: soft ? hard + 10 : hard, soft, hard }
}
const vals = (cards: number[]): number[] => cards.map(val)

// module-private ground truth for validators only (never imported by engine/UI code)
const TRUTH = new WeakMap<Table, { shoe: number[]; pos: number; hole: number }>()
export function __truthForValidation(t: Table) { return TRUTH.get(t)! }

export class Table {
  readonly rng: () => number
  seats: SeatState[] = []
  dealer: number[] = []         // face-up dealer cards (hole excluded until revealed)
  dealerFull: number[] = []     // set only after reveal
  phase: Phase = 'IDLE'
  round = 0
  shoesPlayed = 0
  active: { seat: number; hand: number } | null = null
  insuranceTaken = new Set<number>()
  private shoe: number[] = []
  private pos = 0
  private hole = -1
  private slot = new Map<number, number>()
  private bs: BasicStrategy
  noise: NoiseCfg = { ...NO_NOISE }
  hooks: TableHooks = {}
  penetration: number

  constructor(readonly rules: Rules, readonly strategy: BasicStrategy, seed = 1, penetration = rules.penetration) {
    this.rng = mulberry32(seed); this.bs = strategy; this.penetration = penetration
    this.shuffle(false)
  }

  get total(): number { return this.rules.decks * 52 }
  get cardsDealt(): number { return this.pos }

  private sync(): void { TRUTH.set(this, { shoe: this.shoe, pos: this.pos, hole: this.hole }) }

  shuffle(signals = true): void {
    const ids: number[] = []
    for (let d = 0; d < this.rules.decks; d++) for (let c = 0; c < 52; c++) ids.push(c)
    for (let i = ids.length - 1; i > 0; i--) { const j = Math.floor(this.rng() * (i + 1)); [ids[i], ids[j]] = [ids[j]!, ids[i]!] }
    this.shoe = ids; this.pos = 0; this.shoesPlayed++
    if (signals && this.noise.emitShuffleSignals) { this.hooks.onSignal?.('shuffle_animation'); this.hooks.onSignal?.('tray_merge'); this.hooks.onSignal?.('shoe_loaded') }
    this.sync()
  }

  needShuffle(): boolean { return this.pos >= this.penetration * this.total || this.pos > this.total - 20 }

  private draw(): number { const c = this.shoe[this.pos++]!; this.sync(); return c }

  /** A face-up card becomes visible: emit it to the "vision" layer, with optional recognition noise. */
  private reveal(c: number, seat: number): void {
    const slot = this.slot.get(seat) ?? 0; this.slot.set(seat, slot + 1)
    let r = c >> 2, s = c & 3
    const n = this.noise
    const missed = this.rng() < n.pMiss
    if (this.rng() < n.pRank) r = (r + 1 + Math.floor(this.rng() * 12)) % 13
    if (this.rng() < n.pSuit) s = (s + 1 + Math.floor(this.rng() * 3)) % 4
    if (!missed) this.hooks.onCard?.({ round: this.round, seat, slot, rank: r, suit: s, truthRank: c >> 2, truthSuit: c & 3, missed })
    else this.hooks.onCard?.({ round: this.round, seat, slot, rank: r, suit: s, truthRank: c >> 2, truthSuit: c & 3, missed: true })
    if (!missed && this.rng() < n.pDouble) this.hooks.onCard?.({ round: this.round, seat, slot, rank: r, suit: s, truthRank: c >> 2, truthSuit: c & 3, missed: false }) // same slot => deduplicated
  }

  configure(seats: { user: boolean }[]): void {
    this.seats = seats.map((s) => ({ user: s.user, bets: { main: 0, pp: 0, t3: 0 }, hands: [], sideResults: { pp: 0, t3: 0, ins: 0 }, natural: false }))
  }

  // ---------------------------------------------------------------- unseen composition for the analysis layer
  legal(seat: number, hi: number): Action[] {
    const h = this.seats[seat]!.hands[hi]!
    const r = this.rules
    if (h.done) return []
    if (h.splitAces && !r.hit_split_aces) return ['STAND']
    const acts: Action[] = ['STAND', 'HIT']
    if (h.cards.length === 2) {
      const { soft, hard } = handTotal(h.cards)
      const dblOk = soft ? r.double_restriction === 'any' : r.double_restriction === 'any' || (r.double_restriction === '9-11' && hard >= 9 && hard <= 11) || (r.double_restriction === '10-11' && hard >= 10 && hard <= 11)
      if (dblOk && (!h.fromSplit || r.double_after_split)) acts.push('DOUBLE')
      if (val(h.cards[0]!) === val(h.cards[1]!) && this.seats[seat]!.hands.length < r.max_split_hands && (val(h.cards[0]!) !== 1 || !h.fromSplit || r.resplit_aces)) acts.push('SPLIT')
      if (r.surrender === 'late' && !h.fromSplit && this.seats[seat]!.hands.length === 1) acts.push('SURRENDER')
    }
    return acts
  }

  // --------------------------------------------------------------------- round flow
  startRound(bets: SeatBets[]): { dealerBJ: boolean } {
    if (this.needShuffle()) this.shuffle(true)
    this.round++; this.slot = new Map(); this.insuranceTaken = new Set(); this.dealerFull = []
    this.seats.forEach((s, i) => { s.bets = bets[i] ?? { main: 0, pp: 0, t3: 0 }; s.hands = []; s.sideResults = { pp: 0, t3: 0, ins: 0 }; s.natural = false })
    const act = this.seats.map((s, i) => (s.bets.main > 0 || s.bets.pp > 0 || s.bets.t3 > 0 ? i : -1)).filter((i) => i >= 0)
    const first: Record<number, number> = {}
    for (const i of act) { first[i] = this.draw(); this.reveal(first[i]!, i) }
    const up = this.draw(); this.dealer = [up]; this.reveal(up, -1)
    for (const i of act) { const c = this.draw(); this.reveal(c, i); this.seats[i]!.hands = [{ cards: [first[i]!, c], stake: 1, fromSplit: false, splitAces: false, done: false, surrendered: false }] }
    this.hole = this.draw(); this.sync()
    // side bets
    for (const i of act) {
      const s = this.seats[i]!, [a, b] = s.hands[0]!.cards as [number, number]
      if (s.bets.pp > 0) {
        if (a >> 2 === b >> 2) {
          const k = a === b ? 'perfect' : SUIT_COLOR[a & 3] === SUIT_COLOR[b & 3] ? 'coloured' : 'mixed'
          s.sideResults.pp = s.bets.pp * (this.rules.sidebet_pays.perfect_pairs[k] ?? PP_PAYS[k as keyof typeof PP_PAYS])
        } else s.sideResults.pp = -s.bets.pp
      }
      if (s.bets.t3 > 0) {
        const k = classify21p3(a, b, up)
        s.sideResults.t3 = k === 'none' ? -s.bets.t3 : s.bets.t3 * (this.rules.sidebet_pays.twentyone_plus_three[k] ?? T3_PAYS[k as keyof typeof T3_PAYS])
      }
    }
    const hv = val(this.hole), uv = val(up)
    const dealerBJ = (uv === 1 && hv === 10) || (uv === 10 && hv === 1)
    for (const i of act) { const s = this.seats[i]!; s.natural = handTotal(s.hands[0]!.cards).total === 21 }
    if (this.rules.dealer_peek && (uv === 1 || uv === 10) && dealerBJ) { this.reveal(this.hole, -1); this.dealerFull = [up, this.hole]; this.settle(true); return { dealerBJ: true } }
    this.phase = 'PLAYER'
    this.advance()
    return { dealerBJ: false }
  }

  /** Insurance/even money (before players act when dealer shows an ace). Simulator decisions only. */
  takeInsurance(seat: number): void { this.insuranceTaken.add(seat) }
  get insuranceOffered(): boolean { return this.phase === 'PLAYER' && this.rules.insurance && this.dealer.length === 1 && val(this.dealer[0]!) === 1 }

  private autoAct(seat: number, hi: number): Action {
    const h = this.seats[seat]!.hands[hi]!
    const L = this.legal(seat, hi)
    const a = this.bs.action(vals(h.cards), val(this.dealer[0]!), { firstDecision: h.cards.length === 2, canSplit: L.includes('SPLIT'), canDouble: L.includes('DOUBLE'), canSurrender: L.includes('SURRENDER') }) as Action
    return L.includes(a) ? a : L.includes('STAND') ? 'STAND' : L[0]!
  }

  /** Move to the next hand that needs a (human) decision, auto-playing non-user seats. */
  advance(): void {
    for (let i = 0; i < this.seats.length; i++) {
      const s = this.seats[i]!
      if (s.bets.main <= 0 && s.hands.length === 0) continue
      for (let hi = 0; hi < s.hands.length; hi++) {
        const h = s.hands[hi]!
        for (;;) {
          if (h.done) break
          const { total, hard } = handTotal(h.cards)
          if (s.bets.main <= 0 || hard > 21 || total === 21 || (hi === 0 && s.natural)) { h.done = true; break }
          if (s.user) { this.active = { seat: i, hand: hi }; return }
          this.apply(i, hi, this.autoAct(i, hi))
        }
      }
    }
    this.active = null
    this.finish()
  }

  act(a: Action): void {
    if (!this.active) return
    const { seat, hand } = this.active
    const L = this.legal(seat, hand)
    this.apply(seat, hand, L.includes(a) ? a : 'STAND')
    this.advance()
  }

  private apply(seat: number, hi: number, a: Action): void {
    const s = this.seats[seat]!, h = s.hands[hi]!
    if (a === 'STAND') h.done = true
    else if (a === 'HIT') { const c = this.draw(); this.reveal(c, seat); h.cards.push(c) }
    else if (a === 'DOUBLE') { h.stake = 2; const c = this.draw(); this.reveal(c, seat); h.cards.push(c); h.done = true }
    else if (a === 'SURRENDER') { h.surrendered = true; h.done = true }
    else if (a === 'SPLIT') {
      const [c1, c2] = h.cards as [number, number]
      const ace = val(c1) === 1
      const n1 = this.draw(); this.reveal(n1, seat); const n2 = this.draw(); this.reveal(n2, seat)
      h.cards = [c1, n1]; h.fromSplit = true; h.splitAces = ace
      s.hands.splice(hi + 1, 0, { cards: [c2, n2], stake: 1, fromSplit: true, splitAces: ace, done: false, surrendered: false })
      if (ace && !this.rules.hit_split_aces) { h.done = true; s.hands[hi + 1]!.done = true }
    }
  }

  private finish(): void {
    const r = this.rules
    this.reveal(this.hole, -1)
    const dv = [val(this.dealer[0]!), val(this.hole)]
    const dc = [this.dealer[0]!, this.hole]
    const live = this.seats.some((s) => s.bets.main > 0 && s.hands.some((h) => !h.surrendered && handTotal(h.cards).hard <= 21 && !(s.natural && !h.fromSplit)))
    for (;;) {
      const hard = dv.reduce((a, b) => a + b, 0), soft = dv.includes(1) && hard + 10 <= 21
      const t = soft ? hard + 10 : hard
      if (t > 21 || t > 17 || (t === 17 && !(soft && r.dealer_hits_soft_17)) || !live) break
      const c = this.draw(); this.reveal(c, -1); dv.push(val(c)); dc.push(c)
    }
    this.dealerFull = dc
    this.settle(false)
  }

  private settle(dealerBJPeek: boolean): void {
    const r = this.rules
    const dv = this.dealerFull.map(val)
    const dh = dv.reduce((a, b) => a + b, 0), dsoft = dv.includes(1) && dh + 10 <= 21
    const dt = dsoft ? dh + 10 : dh
    const dNat = dv.length === 2 && dt === 21
    for (const [i, s] of this.seats.entries()) {
      const b = s.bets.main
      if (b > 0 && this.insuranceTaken.has(i) && !s.natural) s.sideResults.ins = dNat ? b : -0.5 * b
      for (const h of s.hands) {
        if (b <= 0) { h.result = 0; continue }
        const nat = s.natural && !h.fromSplit
        if (dealerBJPeek) { h.result = nat ? (this.insuranceTaken.has(i) ? b : 0) : -b; h.outcome = nat ? (this.insuranceTaken.has(i) ? 'even money' : 'push') : 'dealer blackjack'; continue }
        const { total, hard } = handTotal(h.cards)
        if (nat) { h.result = this.insuranceTaken.has(i) ? b : dNat ? 0 : b * r.blackjack_payout; h.outcome = this.insuranceTaken.has(i) ? 'even money' : dNat ? 'push' : 'blackjack'; continue }
        if (h.surrendered) { h.result = -0.5 * b; h.outcome = 'surrender'; continue }
        if (hard > 21) { h.result = -b * h.stake; h.outcome = 'bust'; continue }
        if (!r.dealer_peek && dNat) { h.result = -b * (r.enhc_original_bet_only ? 1 : h.stake); h.outcome = 'dealer blackjack'; continue }
        if (dt > 21 || total > dt) { h.result = b * h.stake; h.outcome = 'win' } else if (total < dt) { h.result = -b * h.stake; h.outcome = 'lose' } else { h.result = 0; h.outcome = 'push' }
      }
    }
    this.phase = 'SETTLED'; this.active = null
  }

  netResult(): number {
    return this.seats.reduce((a, s) => a + s.hands.reduce((x, h) => x + (h.result ?? 0), 0) + s.sideResults.pp + s.sideResults.t3 + s.sideResults.ins, 0)
  }

  collect(): void { this.hooks.onRoundEnd?.(this.round); this.phase = 'IDLE' }
}

const T3 = ['none', 'flush', 'straight', 'three_of_a_kind', 'straight_flush', 'suited_trips']
export function classify21p3(a: number, b: number, c: number): string {
  const ra = a >> 2, rb = b >> 2, rc = c >> 2
  const suited = (a & 3) === (b & 3) && (b & 3) === (c & 3)
  const trips = ra === rb && rb === rc
  const seq = (x: number, y: number, z: number) => x !== y && y !== z && x !== z && Math.max(x, y, z) - Math.min(x, y, z) === 2
  const lo = [ra + 1, rb + 1, rc + 1] as [number, number, number]
  const hi = lo.map((v) => (v === 1 ? 14 : v)) as [number, number, number]
  const straight = seq(...lo) || seq(...hi)
  return T3[trips && suited ? 5 : straight && suited ? 4 : trips ? 3 : straight ? 2 : suited ? 1 : 0]!
}
