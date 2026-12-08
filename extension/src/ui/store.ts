import { useSyncExternalStore } from 'react'
import { loadStrategy, PROFILE_NAMES, type BasicStrategy } from '../core/basic'
import { ShoeTracker, ev, type BJEvent } from '../core/tracker'
import { decideFast, mergeL3, type Decision, type DecisionInput } from '../core/engine'
import { valueCounts10 } from '../core/cards'
import { Table, handTotal, NO_NOISE, type Action, type NoiseCfg, type SeatBets } from '../sim/table'
import { PerfBook, memoryMB, hasWebGPU } from './perf'
import { saveSession, loadSession, clearSession, appendArchive, loadArchive } from './persist'
import type { SideBetResult } from '../core/sidebets'
import { takeInsurance } from '../core/deviations'
import type { ActionEV } from '../core/ev'

export interface Settings {
  profile: string; seats: number; userSeats: boolean[]; bankroll: number; minBet: number; maxBet: number; kappa: number
  seed: number; ppBet: number; t3Bet: number; noise: NoiseCfg; compact: boolean; system: string; budgetMs: number
  backendUrl: string; shortcuts: Record<string, string>
}
export const DEFAULT_SHORTCUTS: Record<string, string> = { newShoe: 'shift+n', deal: ' ', hit: 'h', stand: 's', double: 'd', split: 'p', surrender: 'r', undo: 'u', confirmShuffle: 'c', pause: 'z' }
export const defaultSettings = (): Settings => ({
  profile: '8D-S17-DAS-3:2', seats: 3, userSeats: [true, false, false, false, false, false, false], bankroll: 1000, minBet: 5, maxBet: 100, kappa: 0.5,
  seed: 1, ppBet: 0, t3Bet: 0, noise: { ...NO_NOISE }, compact: true, system: 'hi_lo', budgetMs: 40, backendUrl: 'http://127.0.0.1:8000', shortcuts: { ...DEFAULT_SHORTCUTS },
})

export interface SeatView { seat: number; user: boolean; cards: number[][]; done: boolean[]; bet: number; decisions: (Decision | null)[]; activeHand: number | null; results: (number | undefined)[]; outcomes: (string | undefined)[]; side: { pp: number; t3: number; ins: number } }
export interface AllocView { source: 'backend' | 'local-approx' | 'manual'; stakes: number[]; exposure: number; reserve: number; edge: number | null; note: string }

export interface LabState {
  running: boolean; paused: boolean; phase: string; round: number; settings: Settings
  snap: ReturnType<ShoeTracker['snapshot']>
  dealerUp: number | null; dealerCards: number[]
  seats: SeatView[]; activeSeat: number | null
  sidebets: { pp: SideBetResult; t3: SideBetResult } | null
  alloc: AllocView | null; bankroll: number; lastNet: number | null; sessionNet: number
  perf: ReturnType<PerfBook['snapshot']>; fps: number; memMB: number | null; webgpu: boolean
  backend: { online: boolean; lastError: string | null; sessionId: string | null }
  l4: { action: string; actions: Record<string, { mean: number; std: number; p_best: number }>; p_best: number; samples: number } | null
  log: string[]; replay: { index: number; total: number } | null
  audit: { mismatchCards: number; truthRemaining: number } | null
  insurance: { offered: boolean; ev: number; take: boolean } | null
  resumable: { events: number } | null
  video: { name: string; frames: number; skipped: number; p50: number; p95: number; cards: number; classifier: string } | null
}

const MAX_LOG = 60
type Listener = () => void

export class Lab {
  s!: LabState
  private listeners = new Set<Listener>()
  private tracker!: ShoeTracker
  private table!: Table
  private strategy!: BasicStrategy
  private worker: Worker | null = null
  private heavy: Worker | null = null
  private heavyPending = new Map<number, (m: Record<string, unknown> | null) => void>()
  private jobId = 0
  private pending = new Map<number, (m: Record<string, unknown>) => void>()
  private perf = new PerfBook()
  private cardT0 = 0
  private firstAnswerLogged = true
  private firstPending = 0   // card-event timestamp whose FIRST answer is waiting to be painted
  private totalPending = 0   // card-event timestamp whose active-hand L3 answer is waiting to be painted
  private emitQueued = false
  private recomputeQueued = false
  private mirrorQueue: BJEvent[] = []
  private mirrorTimer: ReturnType<typeof setInterval> | null = null
  private healthTimer: ReturnType<typeof setInterval> | null = null
  private saveTimer: ReturnType<typeof setTimeout> | null = null
  private replayTimer: ReturnType<typeof setTimeout> | null = null
  private replayTracker: ShoeTracker | null = null
  private truthCheck: (() => { mismatch: number; truthRemaining: number }) | null = null

  constructor(settings: Settings = defaultSettings()) {
    this.build(settings)
    void this.checkResumable()
  }

  // ------------------------------------------------------------ plumbing
  subscribe = (l: Listener): (() => void) => { this.listeners.add(l); return () => this.listeners.delete(l) }
  getState = (): LabState => this.s

  private emit(): void {
    if (this.emitQueued) return
    this.emitQueued = true
    const run = (): void => {
      this.emitQueued = false; this.refresh(); this.listeners.forEach((l) => l())
      // latency is measured up to the paint of the result (end of the frame), never before it
      const now = performance.now()
      if (this.firstPending) { this.perf.rec('firstAnswer', now - this.firstPending); this.firstPending = 0 }
      if (this.totalPending) { this.perf.rec('total', now - this.totalPending); this.totalPending = 0 }
    }
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(run); else queueMicrotask(run)
  }

  private log(m: string): void { this.s = { ...this.s, log: [`${new Date().toLocaleTimeString()} ${m}`, ...this.s.log].slice(0, MAX_LOG) } }

  private build(settings: Settings): void {
    this.strategy = loadStrategy(settings.profile)
    const rules = this.strategy.rules
    this.tracker = new ShoeTracker({ decks: rules.decks, penetration: settings.profile.includes('') ? rules.penetration : 0.5, freshStart: true })
    this.table = new Table(rules, this.strategy, settings.seed)
    this.table.noise = { ...settings.noise }
    this.table.configure(Array.from({ length: settings.seats }, (_, i) => ({ user: settings.userSeats[i] ?? false })))
    this.table.hooks = {
      onCard: (c) => {
        this.cardT0 = performance.now(); this.firstAnswerLogged = false
        const t = performance.now()
        const e = ev('CARD', { roundId: c.round, seat: c.seat, slot: c.slot, rank: c.rank, suit: c.suit, provenance: 'simulator', ts: t / 1000 })
        if (c.missed) return
        this.tracker.submit(e); this.mirror(e)
        this.perf.rec('tracking', performance.now() - t)
      },
      onSignal: (k) => { const e = ev('SIGNAL', { payload: { kind: k }, provenance: 'simulator', ts: performance.now() / 1000 }); this.tracker.submit(e); this.mirror(e); this.log(`signal: ${k}`) },
      onRoundEnd: (r) => {
        const e = ev('ROUND_END', { roundId: r, provenance: 'simulator' }); this.tracker.submit(e); this.mirror(e)
        // bounded memory in very long sessions: older shoes are moved to IndexedDB (still exportable)
        if (this.tracker.archive.length > 5) this.tracker.compact(4, (old) => { void appendArchive(old).catch(() => { /* storage unavailable: history of old shoes is simply dropped */ }) })
      },
    }
    this.s = {
      running: false, paused: false, phase: 'IDLE', round: 0, settings, snap: this.tracker.snapshot(), dealerUp: null, dealerCards: [], seats: [], activeSeat: null,
      sidebets: null, alloc: null, bankroll: settings.bankroll, lastNet: null, sessionNet: 0, perf: this.perf.snapshot(), fps: 0, memMB: memoryMB(), webgpu: hasWebGPU(),
      backend: { online: false, lastError: null, sessionId: null }, l4: null, log: [], replay: null, audit: null, insurance: null, resumable: this.s?.resumable ?? null, video: null,
    }
    this.initWorker()
    this.refresh()
  }

  private initWorker(): void {
    this.worker?.terminate()
    try {
      this.worker = new Worker(new URL('../worker/engine.worker.ts', import.meta.url), { type: 'module' })
      this.worker.onmessage = (e: MessageEvent<Record<string, unknown>>) => { const cb = this.pending.get(e.data.id as number); if (cb) { this.pending.delete(e.data.id as number); cb(e.data) } }
      this.worker.postMessage({ kind: 'warmup', profile: this.s?.settings.profile ?? 'bootstrap' })
    } catch { this.worker = null }
  }

  private ask(msg: Record<string, unknown>): Promise<Record<string, unknown> | null> {
    if (!this.worker) return Promise.resolve(null)
    const id = ++this.jobId
    return new Promise((res) => { this.pending.set(id, (m) => { if (m.kind === 'error') { this.log(`worker error: ${String(m.error)}`); this.emit() } res(m.kind === 'cancelled' || m.kind === 'error' ? null : m) }); this.worker!.postMessage({ ...msg, id }) })
  }

  /** Long jobs (stake sizing) run on their own thread and are terminated outright when the state moves on. */
  private askHeavy(msg: Record<string, unknown>): Promise<Record<string, unknown> | null> {
    try {
      if (!this.heavy) {
        this.heavy = new Worker(new URL('../worker/heavy.worker.ts', import.meta.url), { type: 'module' })
        this.heavy.onmessage = (e: MessageEvent<Record<string, unknown>>) => { const cb = this.heavyPending.get(e.data.id as number); if (cb) { this.heavyPending.delete(e.data.id as number); if (e.data.kind === 'error') { this.log(`heavy worker error: ${String(e.data.error)}`); cb(null) } else cb(e.data) } }
      }
    } catch { return Promise.resolve(null) }
    const id = ++this.jobId
    return new Promise((res) => { this.heavyPending.set(id, res); this.heavy!.postMessage({ ...msg, id }) })
  }
  private cancelHeavy(): void {
    if (!this.heavy || this.heavyPending.size === 0) return
    this.heavy.terminate(); this.heavy = null
    for (const cb of this.heavyPending.values()) cb(null)
    this.heavyPending.clear()
  }

  // ------------------------------------------------------- derived view
  private seatViews(decisions: Map<string, Decision>): SeatView[] {
    const t = this.table
    return t.seats.map((st, i) => ({
      seat: i, user: st.user, cards: st.hands.map((h) => h.cards.slice()), done: st.hands.map((h) => h.done), bet: st.bets.main,
      decisions: st.hands.map((_, hi) => decisions.get(`${i}:${hi}`) ?? null),
      activeHand: t.active && t.active.seat === i ? t.active.hand : null, results: st.hands.map((h) => h.result), outcomes: st.hands.map((h) => h.outcome), side: { ...st.sideResults },
    }))
  }

  private decisions = new Map<string, Decision>()

  private refresh(): void {
    const t = this.table
    const t0 = performance.now()
    const snap = this.tracker.snapshot()
    const ins = t.insuranceOffered ? (() => { const c10 = valueCounts10(this.tracker.shoe.counts); const n = c10.reduce((a, b) => a + b, 0); const ev_ = 0.5 * (3 * (c10[9]! / n) - 1); return { offered: true, ev: ev_, take: ev_ > 0 || takeInsurance(snap.counts.hi_lo!.true) } })() : null
    let audit: LabState['audit'] = null
    if (this.truthCheck && !this.s.settings.compact) { const r = this.truthCheck(); audit = { mismatchCards: r.mismatch, truthRemaining: r.truthRemaining } }
    this.s = {
      ...this.s, snap, phase: t.phase, round: t.round, dealerUp: t.dealer[0] ?? null, dealerCards: t.dealerFull.length ? t.dealerFull : t.dealer, seats: this.seatViews(this.decisions),
      activeSeat: t.active?.seat ?? null, perf: this.perf.snapshot(), fps: this.perf.fps, memMB: memoryMB(), audit, insurance: ins,
    }
    this.perf.rec('render', performance.now() - t0)
    this.perf.tick()
  }

  // -------------------------------------------------------- computation
  private scheduleRecompute(): void {
    if (this.recomputeQueued) return
    this.recomputeQueued = true
    queueMicrotask(() => { this.recomputeQueued = false; void this.recompute() })
  }

  private input(seat: number, hi: number): DecisionInput | null {
    const t = this.table; const st = t.seats[seat]; const h = st?.hands[hi]
    if (!h || t.dealer.length === 0) return null
    const snap = this.tracker.snapshot()
    const L = t.legal(seat, hi)
    return {
      hand: h.cards.map((c) => [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10][c >> 2]!), up: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10][t.dealer[0]! >> 2]!,
      counts10: valueCounts10(this.tracker.shoe.counts), shoeId: snap.shoeId, roundId: t.round, stateVersion: snap.version, tc: snap.counts.hi_lo!.true,
      first: h.cards.length === 2 && !h.fromSplit, canDouble: L.includes('DOUBLE'), canSplit: L.includes('SPLIT'), canSurrender: L.includes('SURRENDER'), shoeReliability: snap.reliability.level,
    }
  }

  private async recompute(): Promise<void> {
    const version = this.tracker.version
    this.cancelHeavy()                                      // any long job was for an older state
    this.worker?.postMessage({ kind: 'version', version })
    const t = this.table
    const tFast = performance.now()
    const todo: { key: string; inp: DecisionInput; fast: Decision }[] = []
    const keep = new Map<string, Decision>()
    if (t.phase === 'PLAYER') {
      t.seats.forEach((st, i) => {
        if (!st.user) return
        st.hands.forEach((h, hi) => {
          if (h.done) return
          const inp = this.input(i, hi); if (!inp) return
          const fast = decideFast(this.strategy, inp)
          keep.set(`${i}:${hi}`, fast); todo.push({ key: `${i}:${hi}`, inp, fast })
        })
      })
    }
    this.decisions = keep
    this.perf.rec('fast', performance.now() - tFast)
    if (!this.firstAnswerLogged) { this.firstAnswerLogged = true; this.firstPending = this.cardT0 }
    const t0Card = this.cardT0; this.cardT0 = 0
    this.emit()
    // side bets for the NEXT round (or current deal) — worker, cancellable by version
    void this.ask({ kind: 'sidebets', version, counts: this.tracker.shoe.counts.slice() }).then((m) => {
      if (!m || this.tracker.version !== version) return
      this.perf.rec('sidebets', m.ms as number)
      this.s = { ...this.s, sidebets: { pp: m.pp as SideBetResult, t3: m.t3 as SideBetResult } }; this.emit()
    })
    // L3 for the active hand first, then the others
    todo.sort((a, b) => (a.key === `${t.active?.seat}:${t.active?.hand}` ? -1 : b.key === `${t.active?.seat}:${t.active?.hand}` ? 1 : 0))
    let first = true
    for (const job of todo) {
      const m = await this.ask({ kind: 'decide', version, profile: this.s.settings.profile, input: job.inp, budgetMs: this.s.settings.budgetMs })
      if (!m || this.tracker.version !== version) return       // obsolete: a newer card arrived
      const r = m.result as { evs: ActionEV[]; depth: number; exact: boolean } | null
      this.perf.rec('l3', m.ms as number)
      if (r) { this.decisions.set(job.key, mergeL3(job.fast, r.evs, r.depth, r.exact, m.ms as number, job.inp)); if (first && t0Card) { this.totalPending = t0Card } ; first = false; this.emit() }
    }
    if (t.phase !== 'PLAYER') void this.computeAllocation(version)
  }

  private async computeAllocation(version: number): Promise<void> {
    const st = this.s.settings
    const nUser = Math.max(1, this.table.seats.filter((x) => x.user).length)
    const b = this.s.backend
    if (b.online && b.sessionId) {
      try {
        const r = await this.http('/analysis/allocation', { session_id: b.sessionId, n_seats: Math.max(nUser, 1), bankroll: this.s.bankroll, min_bet: st.minBet, max_bet: st.maxBet, kappa: st.kappa, reserve_double: 1.0, include_sidebets: true, n_rounds: 4000 })
        if (this.tracker.version !== version) return
        if (r.status === 'INDETERMINATE') { this.s = { ...this.s, alloc: { source: 'backend', stakes: [], exposure: 0, reserve: 0, edge: null, note: 'INDETERMINATE: ' + (r.reason ?? []).join('; ') } }; this.emit(); return }
        const stakes = Object.values(r.allocation.stakes as Record<string, number>)
        const main = stakes.slice(0, nUser)
        this.s = { ...this.s, alloc: { source: 'backend', stakes: main, exposure: r.allocation.exposure, reserve: r.allocation.reserve_doubles_splits, edge: null, note: `joint Monte-Carlo, seat correlation ${(r.seat_correlation[0]?.[1] ?? 0).toFixed?.(2) ?? 'n/a'}` } }
        this.emit(); return
      } catch { /* fall through to local */ }
    }
    const m = await this.askHeavy({ kind: 'edge', profile: st.profile, counts10: valueCounts10(this.tracker.shoe.counts), depth: 2 })
    if (!m || this.tracker.version !== version) return
    const edge = m.ev as number
    const rel = this.tracker.reliability().level
    const sigma2 = 1.3, rho = 0.35 // rho: measured seat correlation ~0.3-0.4 (Python joint MC); approximate here
    const kEff = 1 + (nUser - 1) * rho
    let stake = edge > 0 && (rel === 'VALIDATED' || rel === 'ESTIMATED') ? (st.kappa * this.s.bankroll * edge) / (sigma2 * kEff) : 0
    stake = stake < st.minBet ? 0 : Math.min(stake, st.maxBet)
    const stakes = Array.from({ length: nUser }, () => stake)
    this.s = { ...this.s, alloc: { source: 'local-approx', stakes, exposure: stakes.reduce((a, c) => a + c * 2, 0), reserve: stakes.reduce((a, c) => a + c, 0), edge, note: stake === 0 ? 'no positive edge (or reliability too low): sit out / table minimum is not forced' : `fractional Kelly on exact composition EV (rho≈${rho} assumed)` } }
    this.emit()
  }

  // ---------------------------------------------------------- commands
  start(): void { this.s = { ...this.s, running: true, paused: false }; this.log('session started'); this.startBackendLoop(); this.emit(); this.scheduleRecompute() }
  pause(): void { this.s = { ...this.s, paused: !this.s.paused }; this.log(this.s.paused ? 'paused' : 'resumed'); this.emit() }
  stop(): void { this.s = { ...this.s, running: false, paused: false }; this.log('session stopped'); void this.persist(); this.emit() }

  private bets(): SeatBets[] {
    const st = this.s.settings
    return this.table.seats.map((seat, i) => {
      if (!seat.user) return { main: st.minBet, pp: 0, t3: 0 }
      const a = this.s.alloc?.stakes
      const userIdx = this.table.seats.slice(0, i).filter((x) => x.user).length
      const sug = a && a[userIdx] !== undefined ? a[userIdx]! : st.minBet
      // allocation may be zero => the user simply does not participate in this round (explicitly allowed)
      return { main: Math.round(sug), pp: st.ppBet, t3: st.t3Bet }
    })
  }

  setSeatBet(seat: number, v: number): void { const a = this.s.alloc ?? { source: 'manual' as const, stakes: [], exposure: 0, reserve: 0, edge: null, note: 'manual' }; const idx = this.table.seats.slice(0, seat).filter((x) => x.user).length; const stakes = a.stakes.slice(); stakes[idx] = Math.max(0, v); this.s = { ...this.s, alloc: { ...a, source: 'manual', stakes, note: 'manual override' } }; this.emit() }

  deal(): void {
    if (!this.s.running || this.s.paused) { if (!this.s.running) this.start(); else return }
    if (this.table.phase === 'PLAYER') return
    if (this.table.phase === 'SETTLED') this.nextRound()
    const bets = this.bets()
    this.truthCheck = null
    const before = this.table.shoesPlayed
    const { dealerBJ } = this.table.startRound(bets)
    if (this.table.shoesPlayed !== before) this.log('shoe changed at cut card (signals emitted)')
    if (dealerBJ) this.log('dealer blackjack (peek)')
    this.installTruthCheck()
    this.afterTableChange()
  }

  act(a: Action): void { if (this.s.paused || this.table.phase !== 'PLAYER') return; this.table.act(a); this.afterTableChange() }
  insure(): void { if (this.table.phase !== 'PLAYER') return; this.table.seats.forEach((s, i) => { if (s.user && s.bets.main > 0) this.table.takeInsurance(i) }); this.log('insurance / even money taken (simulator)'); this.emit() }

  private afterTableChange(): void {
    if (this.table.phase === 'SETTLED') {
      const net = this.table.netResult()
      this.s = { ...this.s, lastNet: net, bankroll: this.s.bankroll + this.userNet(), sessionNet: this.s.sessionNet + this.userNet() }
    }
    this.scheduleSave(); this.scheduleRecompute(); this.emit()
  }

  private userNet(): number { return this.table.seats.reduce((a, s) => a + (s.user ? s.hands.reduce((x, h) => x + (h.result ?? 0), 0) + s.sideResults.pp + s.sideResults.t3 + s.sideResults.ins : 0), 0) }

  nextRound(): void { if (this.table.phase === 'SETTLED') { this.table.collect(); this.decisions = new Map(); this.scheduleRecompute(); this.emit() } }

  newShoe(): void {
    const e = ev('NEW_SHOE', { provenance: 'manual', ts: performance.now() / 1000 }); this.tracker.submit(e); this.mirror(e)
    if (this.table.phase !== 'PLAYER') this.table.shuffle(false)       // keep the simulated physical shoe consistent with the declaration
    this.log('NEW SHOE declared: counts, penetration and caches reset; previous shoe archived'); this.decisions = new Map(); this.s = { ...this.s, l4: null }; this.scheduleRecompute(); this.emit()
  }
  confirmShuffle(): void { for (const t of ['SHUFFLE_END', 'NEW_SHOE'] as const) { const e = ev(t, { provenance: 'manual' }); this.tracker.submit(e); this.mirror(e) } this.log('shuffle confirmed'); this.scheduleRecompute(); this.emit() }
  shuffleStart(): void { const e = ev('SHUFFLE_START', { provenance: 'manual' }); this.tracker.submit(e); this.mirror(e); this.log('shuffle started'); this.emit() }
  cancelShuffle(): void { const e = ev('CANCEL_SHUFFLE', { provenance: 'manual' }); this.tracker.submit(e); this.mirror(e); this.scheduleRecompute(); this.emit() }
  undo(): void { const e = ev('UNDO_RESET', { provenance: 'manual' }); this.tracker.submit(e); this.log('undo reset'); this.scheduleRecompute(); this.emit() }
  resume(): void { const e = ev('RESUME', { provenance: 'manual' }); this.tracker.submit(e); this.log('tracking resumed'); this.scheduleRecompute(); this.emit() }
  markUnknown(n: number): void { const e = ev('MARK_UNKNOWN', { payload: { n }, provenance: 'manual' }); this.tracker.submit(e); this.mirror(e); this.log(`${n} unknown dealt card(s) marked`); this.scheduleRecompute(); this.emit() }
  setDealt(n: number): void { const e = ev('SET_DEALT', { payload: { n }, provenance: 'manual' }); this.tracker.submit(e); this.mirror(e); this.log(`dealt-before-tracking set to ${n}`); this.scheduleRecompute(); this.emit() }
  correct(eventId: number, rank: number, suit: number): void { const e = ev('CORRECT', { payload: { target: eventId, rank, suit }, provenance: 'manual' }); this.tracker.submit(e); this.log(`event ${eventId} corrected; statistics recomputed`); this.decisions = new Map(); this.scheduleRecompute(); this.emit() }
  voidEvent(eventId: number): void { const e = ev('VOID', { payload: { target: eventId }, provenance: 'manual' }); this.tracker.submit(e); this.decisions = new Map(); this.scheduleRecompute(); this.emit() }
  cardEvents(): BJEvent[] { return this.tracker.journal.filter((e) => e.type === 'CARD') }

  dispose(): void { this.cancelHeavy(); for (const t of [this.healthTimer, this.mirrorTimer]) if (t) clearInterval(t); this.healthTimer = null; this.mirrorTimer = null; this.worker?.terminate() }

  reset(): void { void clearSession(); this.stopReplay(); this.build({ ...this.s.settings }); this.emit() }
  applySettings(p: Partial<Settings>): void {
    const next = { ...this.s.settings, ...p }
    const structural = p.profile !== undefined || p.seats !== undefined || p.seed !== undefined || p.userSeats !== undefined
    if (structural) { this.build(next); this.log('configuration applied (new session)') } else { this.s = { ...this.s, settings: next }; this.table.noise = { ...next.noise }; this.table.penetration = this.strategy.rules.penetration }
    this.scheduleSave(); this.emit()
  }
  injectFalseShuffle(): void { const e = ev('SIGNAL', { payload: { kind: 'shuffle_animation' }, provenance: 'simulator' }); this.tracker.submit(e); this.log('injected: false shuffle signal'); this.emit() }
  interruptStream(n = 6): void { const prev = this.table.noise.pMiss; this.table.noise.pMiss = 1; let k = 0; const h = this.table.hooks.onCard!; this.table.hooks.onCard = (c) => { h(c); if (++k >= n) { this.table.noise.pMiss = prev; this.table.hooks.onCard = h; this.log('stream restored') } }; this.log(`injected: stream interruption for ${n} cards (cards will be missed)`) ; this.emit() }

  private installTruthCheck(): void {
    void import('../sim/validation').then(({ compareToTruth }) => { this.truthCheck = () => compareToTruth(this.table, this.tracker.shoe.counts) })
  }

  // ------------------------------------------------------------ replay
  replay(speed = 25): void {
    const events = this.tracker.journal.slice()
    if (!events.length) return
    this.stopReplay()
    const st = this.s.settings; const rules = this.strategy.rules
    this.replayTracker = new ShoeTracker({ decks: rules.decks, penetration: rules.penetration, freshStart: true, sessionId: 'RPL' })
    let i = 0
    const step = (): void => {
      const batch = Math.max(1, Math.floor(speed / 10))
      for (let k = 0; k < batch && i < events.length; k++, i++) { const e = { ...events[i]! }; this.replayTracker!.submit(e) }
      this.s = { ...this.s, snap: this.replayTracker!.snapshot(), replay: { index: i, total: events.length } }
      this.listeners.forEach((l) => l())
      if (i < events.length) this.replayTimer = setTimeout(step, 1000 / 30)
      else { this.log(`replay finished: ${events.length} events, final reliability ${this.replayTracker!.reliability().level}`); this.s = { ...this.s, replay: null }; this.replayTracker = null; this.emit() }
    }
    void st; step()
  }
  stopReplay(): void { if (this.replayTimer) clearTimeout(this.replayTimer); this.replayTimer = null; this.replayTracker = null; if (this.s?.replay) { this.s = { ...this.s, replay: null }; this.emit() } }

  /** Full session = events compacted into IndexedDB + the in-memory journal. */
  async exportAll(): Promise<string> {
    let archived: BJEvent[] = []
    try { archived = await loadArchive() } catch { /* no storage: export what is in memory */ }
    return JSON.stringify({ app: 'blackjack-vision-lab', version: 1, settings: this.s.settings, snapshot: { ...this.s.snap, composition: Array.from(this.s.snap.composition) }, journal: [...archived, ...this.tracker.journal] }, null, 1)
  }

  importJournal(json: string): void {
    const d = JSON.parse(json) as { journal: BJEvent[] }
    if (!Array.isArray(d.journal)) throw new Error('not a lab export')
    this.reset()
    for (const e of d.journal) { if (e.type === 'CARD' || e.type === 'SIGNAL' || e.type === 'NEW_SHOE' || e.type === 'MARK_UNKNOWN' || e.type === 'SET_DEALT') this.tracker.submit({ ...e }) }
    this.log(`imported ${d.journal.length} events (replay-only: the simulated table is not driven by them)`); this.scheduleRecompute(); this.emit()
  }

  /** Feed card events produced by the (local, authorised) video analysis service. */
  ingestVisionEvents(events: { type: string; round_id: number; seat: number; slot: number; rank: number; suit: number; confidence: number }[]): void {
    for (const x of events) { if (x.type !== 'CARD') continue; const e = ev('CARD', { roundId: x.round_id, seat: x.seat, slot: x.slot, rank: x.rank, suit: x.suit, confidence: x.confidence, provenance: 'vision' }); this.tracker.submit(e); this.mirror(e) }
    this.log(`ingested ${events.length} vision events`); this.scheduleRecompute(); this.emit()
  }

  // ------------------------------------------------------- persistence
  private scheduleSave(): void { if (this.saveTimer) return; this.saveTimer = setTimeout(() => { this.saveTimer = null; void this.persist() }, 600) }
  private async persist(): Promise<void> { try { await saveSession({ settings: this.s.settings, journal: this.tracker.journal, bankroll: this.s.bankroll, savedAt: Date.now() }) } catch { /* storage unavailable: app works without it */ } }
  private async checkResumable(): Promise<void> { try { const d = await loadSession(); if (d && d.journal.length) { this.s = { ...this.s, resumable: { events: d.journal.length } }; this.emit() } } catch { /* ignore */ } }
  async resumeSession(): Promise<void> {
    const d = await loadSession(); if (!d) return
    this.build({ ...defaultSettings(), ...d.settings })
    for (const e of d.journal) this.tracker.submit({ ...e })
    // the simulated physical shoe cannot be recovered: declare a new shoe explicitly instead of pretending continuity
    const e = ev('NEW_SHOE', { provenance: 'manual' }); this.tracker.submit(e)
    this.s = { ...this.s, bankroll: d.bankroll, resumable: null }; this.log(`resumed: ${d.journal.length} journal events restored; new shoe declared (simulated table restarts)`); this.scheduleRecompute(); this.emit()
  }

  // ----------------------------------------------------------- backend
  private async http(path: string, body?: unknown): Promise<any> { // eslint-disable-line @typescript-eslint/no-explicit-any
    const c = new AbortController(); const to = setTimeout(() => c.abort(), 4000)
    try {
      const r = await fetch(this.s.settings.backendUrl + path, { method: body ? 'POST' : 'GET', headers: body ? { 'content-type': 'application/json' } : undefined, body: body ? JSON.stringify(body) : undefined, signal: c.signal })
      if (!r.ok) throw new Error(`${r.status}`)
      return await r.json()
    } finally { clearTimeout(to) }
  }
  private startBackendLoop(): void {
    if (this.healthTimer) return
    const check = async (): Promise<void> => {
      try {
        await this.http('/health')
        let sid = this.s.backend.sessionId
        if (!sid) { const r = await this.http('/sessions', { profile: this.s.settings.profile, fresh_start: true, n_seats: this.s.settings.seats }); sid = r.session_id as string; this.mirrorQueue = this.tracker.journal.slice() }
        this.s = { ...this.s, backend: { online: true, lastError: null, sessionId: sid } }
      } catch (err) { this.s = { ...this.s, backend: { online: false, lastError: String(err), sessionId: null } } }
      this.emit()
    }
    void check(); this.healthTimer = setInterval(check, 5000)
    this.mirrorTimer = setInterval(() => void this.flushMirror(), 500)
  }
  private mirror(e: BJEvent): void { if (this.s?.backend.online) { if (this.mirrorQueue.length < 5000) this.mirrorQueue.push(e) } }
  private async flushMirror(): Promise<void> {
    const sid = this.s.backend.sessionId
    if (!sid || !this.mirrorQueue.length) return
    const batch = this.mirrorQueue.splice(0, 200)
    try { await this.http('/events', { session_id: sid, events: batch.map((e) => ({ type: e.type, ts: e.ts, round_id: e.roundId, seat: e.seat, slot: e.slot, rank: e.rank, suit: e.suit, confidence: e.confidence, provenance: e.provenance, payload: e.payload })) }) }
    catch { this.mirrorQueue.unshift(...batch); this.s = { ...this.s, backend: { ...this.s.backend, online: false } } }
  }
  async deepAnalysis(): Promise<void> {
    const t = this.table; const a = t.active; const sid = this.s.backend.sessionId
    if (!a || !sid) { this.log('deep analysis needs an active hand and the backend online'); this.emit(); return }
    await this.flushMirror()
    const inp = this.input(a.seat, a.hand)!
    try {
      const r = await this.http('/analysis/decision', { session_id: sid, hand: inp.hand, up: inp.up, max_level: 4, budget_ms: 40, round_id: t.round, can_double: inp.canDouble, can_split: inp.canSplit, can_surrender: inp.canSurrender })
      for (let i = 0; i < 40; i++) {
        const j = await this.http(`/simulation/results?job_id=${r.level4_job}`)
        if (j.status === 'done') { const x = j.result; this.s = { ...this.s, l4: { action: x.best, actions: x.actions, p_best: x.p_best, samples: x.samples } }; this.emit(); return }
        if (j.status !== 'running') return
        await new Promise((res) => setTimeout(res, 150))
      }
    } catch (e) { this.log(`deep analysis failed: ${String(e)}`); this.emit() }
  }
  async analyseVideo(file: File): Promise<void> {
    this.log(`uploading ${file.name} to the LOCAL analysis service (authorised sources only)…`); this.emit()
    try {
      const fd = new FormData(); fd.append('file', file)
      const r = await fetch(this.s.settings.backendUrl + '/vision/analyze', { method: 'POST', body: fd })
      if (!r.ok) throw new Error(String(r.status))
      const d = await r.json() as { events: Parameters<Lab['ingestVisionEvents']>[0]; frames: number; skipped: number; ms_per_frame_p50: number; ms_per_frame_p95: number; cards: number; classifier: string }
      this.s = { ...this.s, video: { name: file.name, frames: d.frames, skipped: d.skipped, p50: d.ms_per_frame_p50, p95: d.ms_per_frame_p95, cards: d.cards, classifier: d.classifier } }
      this.ingestVisionEvents(d.events); this.log(`video: ${d.frames} frames (${d.skipped} skipped as identical), p95 ${d.ms_per_frame_p95.toFixed(1)} ms/frame`)
    } catch (e) { this.log(`video analysis failed: ${String(e)}`) }
    this.emit()
  }
}

export const PROFILES = PROFILE_NAMES
let singleton: Lab | null = null
export const getLab = (): Lab => (singleton ??= new Lab())
export function useLab(): LabState { const lab = getLab(); return useSyncExternalStore(lab.subscribe, lab.getState) }
export { handTotal }
