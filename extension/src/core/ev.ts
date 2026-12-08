/**
 * Composition-dependent expected value solver (mirrors decision_engine/ev.py).
 * EVs are per ONE initial unit and include doubles/splits. Vector: [ev, win, lose, push, bust].
 * When the dealer peeks, EVs are conditional on the dealer NOT holding a natural.
 */
import { dealerDistribution, type DealerDist } from './dealer'
import type { Rules } from './rules'

export type Vec = [number, number, number, number, number]
export const ACTIONS = ['STAND', 'HIT', 'DOUBLE', 'SPLIT', 'SURRENDER'] as const
export type Action = (typeof ACTIONS)[number]

export class Cancelled extends Error {}
export class Timeout extends Error {}

const BUST: Vec = [-1, 0, 1, 0, 1]
const add = (a: Vec, b: Vec, w: number): void => { for (let i = 0; i < 5; i++) a[i]! += w * b[i]! }
const zero = (): Vec => [0, 0, 0, 0, 0]

export const bestTotal = (hard: number, ace: boolean): number => (ace && hard + 10 <= 21 ? hard + 10 : hard)
export const isSoft = (hard: number, ace: boolean): boolean => ace && hard + 10 <= 21

const key = (c: number[]): string => c.join(',')
const take = (c: number[], v: number): number[] => { const n = c.slice(); n[v - 1]!--; return n }

export class EVContext {
  truncated = false
  nodes = 0
  private dcache = new Map<string, DealerDist>()
  private memo = new Map<string, Vec>()
  constructor(
    readonly rules: Rules,
    readonly up: number,
    private cancel?: () => boolean,
    private deadline?: number,
  ) {}

  setDeadline(d: number | undefined): void { this.deadline = d }

  check(): void {
    if ((++this.nodes & 63) === 0) {
      if (this.cancel?.()) throw new Cancelled()
      if (this.deadline !== undefined && performance.now() > this.deadline) throw new Timeout()
    }
  }

  dealer(c: number[]): DealerDist {
    const k = key(c)
    let d = this.dcache.get(k)
    if (!d) { d = dealerDistribution(c, this.up, this.rules.dealer_hits_soft_17, this.rules.dealer_peek); this.dcache.set(k, d) }
    return d
  }

  standVec(total: number, c: number[], stake = 1): Vec {
    const { p, pBJ } = this.dealer(c)
    const bust = p[5]!
    let win = bust, loseNb = 0
    for (let i = 0; i < 5; i++) { if (17 + i < total) win += p[i]!; else if (17 + i > total) loseNb += p[i]! }
    const push = total >= 17 && total <= 21 ? p[total - 17]! : 0
    if (total < 17) loseNb = this.rules.dealer_peek ? 1 - bust : 1 - pBJ - bust
    if (this.rules.dealer_peek) return [stake * (win - loseNb), win, loseNb, push, 0]
    const mult = this.rules.enhc_original_bet_only ? 1 : stake
    return [stake * (win - loseNb) - pBJ * mult, win, loseNb + pBJ, push, 0]
  }

  play(hard: number, ace: boolean, c: number[], depth: number): Vec {
    if (hard > 21) return BUST
    const k = `${hard},${ace ? 1 : 0},${depth},${key(c)}`
    const m = this.memo.get(k)
    if (m) return m
    this.check()
    const t = bestTotal(hard, ace)
    const stand = this.standVec(t, c)
    let res = stand
    if (t < 21) {
      if (depth <= 0) this.truncated = true
      else {
        const n = c.reduce((a, b) => a + b, 0)
        if (n > 0) {
          const hit = zero()
          for (let v = 1; v <= 10; v++) {
            const cnt = c[v - 1]!
            if (cnt) add(hit, this.play(hard + v, ace || v === 1, take(c, v), depth - 1), cnt / n)
          }
          if (hit[0] > stand[0]) res = hit
        }
      }
    }
    this.memo.set(k, res)
    return res
  }

  hitVec(hard: number, ace: boolean, c: number[], depth: number): Vec {
    const n = c.reduce((a, b) => a + b, 0)
    const out = zero()
    for (let v = 1; v <= 10; v++) {
      const cnt = c[v - 1]!
      if (cnt) add(out, this.play(hard + v, ace || v === 1, take(c, v), depth - 1), cnt / n)
    }
    return out
  }

  doubleAllowed(hard: number, ace: boolean): boolean {
    const r = this.rules.double_restriction
    if (isSoft(hard, ace)) return r === 'any'
    return r === 'any' || (r === '9-11' && hard >= 9 && hard <= 11) || (r === '10-11' && hard >= 10 && hard <= 11)
  }

  doubleVec(hard: number, ace: boolean, c: number[]): Vec {
    const n = c.reduce((a, b) => a + b, 0)
    const out = zero()
    for (let v = 1; v <= 10; v++) {
      const cnt = c[v - 1]!
      if (!cnt) continue
      const h = hard + v
      const vec: Vec = h > 21 ? [-2, 0, 1, 0, 1] : this.standVec(bestTotal(h, ace || v === 1), take(c, v), 2)
      add(out, vec, cnt / n)
    }
    return out
  }

  splitVec(v: number, c: number[], handsLeft: number, depth: number): Vec {
    const k = `S${v},${handsLeft},${depth},${key(c)}`
    const m = this.memo.get(k)
    if (m) return m
    const n = c.reduce((a, b) => a + b, 0)
    const acc = zero()
    for (let d = 1; d <= 10; d++) {
      const cnt = c[d - 1]!
      if (cnt) add(acc, this.splitHand(v, d, take(c, d), handsLeft, depth), cnt / n)
    }
    const res: Vec = [2 * acc[0], acc[1], acc[2], acc[3], acc[4]]
    this.memo.set(k, res)
    return res
  }

  private splitHand(v: number, d: number, c: number[], handsLeft: number, depth: number): Vec {
    this.check()
    const r = this.rules
    const hard = v + d
    const ace = v === 1 || d === 1
    const t = bestTotal(hard, ace)
    if (v === 1 && !r.hit_split_aces) {
      let best = this.standVec(t, c)
      if (d === 1 && r.resplit_aces && handsLeft > 0) {
        const sp = this.splitVec(1, c, handsLeft - 1, depth)
        if (sp[0] > best[0]) best = sp
      }
      return best
    }
    let best = this.play(hard, ace, c, depth)
    if (r.double_after_split && this.doubleAllowed(hard, ace)) { const dv = this.doubleVec(hard, ace, c); if (dv[0] > best[0]) best = dv }
    if (d === v && handsLeft > 0) { const sp = this.splitVec(v, c, handsLeft - 1, depth); if (sp[0] > best[0]) best = sp }
    return best
  }
}

export interface ActionEV { action: Action; ev: number; p_win: number; p_lose: number; p_push: number; p_bust: number; exact: boolean }

export interface EvalOpts { depth?: number; canDouble?: boolean; canSplit?: boolean; canSurrender?: boolean; ctx?: EVContext }

export function evaluateActions(rules: Rules, hand: number[], up: number, counts10: number[], o: EvalOpts = {}): ActionEV[] {
  const depth = o.depth ?? 4
  const ctx = o.ctx ?? new EVContext(rules, up)
  const hard = hand.reduce((a, b) => a + b, 0)
  const ace = hand.includes(1)
  const t = bestTotal(hard, ace)
  const out: ActionEV[] = []
  const push = (action: Action, v: Vec, exact = true): void => { out.push({ action, ev: v[0], p_win: v[1], p_lose: v[2], p_push: v[3], p_bust: v[4], exact }) }
  ctx.truncated = false
  push('STAND', ctx.standVec(t, counts10))
  if (t < 21) { ctx.truncated = false; const hv = ctx.hitVec(hard, ace, counts10, depth); push('HIT', hv, !ctx.truncated) }
  const first = hand.length === 2
  if (first && (o.canDouble ?? true) && t < 21 && ctx.doubleAllowed(hard, ace)) push('DOUBLE', ctx.doubleVec(hard, ace, counts10))
  if (first && (o.canSplit ?? true) && hand[0] === hand[1]) push('SPLIT', ctx.splitVec(hand[0]!, counts10, rules.max_split_hands - 2, depth), false)
  if (first && (o.canSurrender ?? true) && rules.surrender === 'late' && !rules.european_no_hole_card) push('SURRENDER', [-0.5, 0, 1, 0, 0])
  return out
}

export function insuranceEV(c: number[]): number {
  const n = c.reduce((a, b) => a + b, 0)
  return n > 0 ? 0.5 * (3 * (c[9]! / n) - 1) : 0
}
