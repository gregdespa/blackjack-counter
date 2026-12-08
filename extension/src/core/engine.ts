/** Tiered decision engine. Level 1/2 are synchronous & allocation-light; level 3 runs in the worker. */
import { BasicStrategy } from './basic'
import { applyDeviation, applicable } from './deviations'
import { evaluateActions, EVContext, Timeout, Cancelled, type ActionEV } from './ev'

export const ACTION_COLORS: Record<string, string> = { HIT: 'orange', STAND: 'green', DOUBLE: 'blue', SPLIT: 'purple', SURRENDER: 'red', INDETERMINATE: 'gray' }

export interface DecisionInput {
  hand: number[]; up: number; counts10: number[]; shoeId: string; roundId: number; stateVersion: number
  tc: number | null; first: boolean; canDouble: boolean; canSplit: boolean; canSurrender: boolean
  shoeReliability: string
}
export interface Decision {
  action: string; reference: string; level: 1 | 2 | 3; evs: Record<string, number>; gap: number
  pWin: number | null; pLose: number | null; pPush: number | null; pBust: number | null
  reliability: string; explanation: string; assumptions: string[]; deviation: string | null
  exact: boolean; depth: number; shoeId: string; roundId: number; stateVersion: number; ms: number
}

const ORD = ['VALIDATED', 'ESTIMATED', 'DEGRADED', 'INDETERMINATE', 'INVALID']
const worse = (a: string, b: string): string => (ORD.indexOf(a) >= ORD.indexOf(b) ? a : b)

/** Level 1 + 2: tables only, no composition solve. Always instantaneous. */
export function decideFast(bs: BasicStrategy, i: DecisionInput): Decision {
  const t0 = performance.now()
  const base = bs.action(i.hand, i.up, { firstDecision: i.hand.length === 2, canSplit: i.canSplit, canDouble: i.canDouble, canSurrender: i.canSurrender })
  const { action, name } = applyDeviation(bs.rules, i.hand, i.up, base, i.tc, { first: i.first, canSplit: i.canSplit, canDouble: i.canDouble })
  const assumptions = [`rules=${bs.rules.name}`, 'unseen = shoe minus visible cards']
  const ap = applicable(bs.rules)
  if (!ap.ok && i.tc !== null) assumptions.push(`count deviations disabled: ${ap.why}`)
  let reliability = i.shoeReliability
  return {
    action: i.shoeReliability === 'INVALID' ? 'INDETERMINATE' : action, reference: base, level: name ? 2 : 1, evs: {}, gap: Infinity,
    pWin: null, pLose: null, pPush: null, pBust: null, reliability,
    explanation: name ? `Index play ${name} (Hi-Lo TC ${i.tc!.toFixed(1)}): ${action} instead of ${base}.` : `Basic strategy: ${base}.`,
    assumptions, deviation: name, exact: false, depth: 0, shoeId: i.shoeId, roundId: i.roundId, stateVersion: i.stateVersion, ms: performance.now() - t0,
  }
}

/** Level 3 with iterative deepening inside `budgetMs`; returns null if not even depth 1 completed. */
export function solveL3(bs: BasicStrategy, i: DecisionInput, budgetMs: number, cancel?: () => boolean): { evs: ActionEV[]; depth: number; exact: boolean } | null {
  const t0 = performance.now()
  const ctx = new EVContext(bs.rules, i.up, cancel, t0 + budgetMs)
  let last: ActionEV[] | null = null, used = 0, exact = false
  for (const depth of [1, 2, 3, 4, 6, 8, 12]) {
    try {
      const res = evaluateActions(bs.rules, i.hand, i.up, i.counts10, { depth, canDouble: i.canDouble, canSplit: i.canSplit, canSurrender: i.canSurrender, ctx })
      last = res; used = depth
      if (res.every((r) => r.action === 'SPLIT' || r.exact)) { exact = true; break }
      // Rigorous early stop: truncation turns un-searched hits into 'stand', so the truncated HIT value is a
      // LOWER bound of its true EV. If HIT already beats every exact alternative, deeper search cannot change
      // the decision (it can only raise HIT further). SPLIT is approximate by design and excluded from the test.
      const best = res.reduce((a, b) => (b.ev > a.ev ? b : a))
      if (best.action === 'HIT' && res.every((r) => r.action === 'HIT' || r.action === 'SPLIT' || r.exact)) { exact = true; break }
      ctx.setDeadline(t0 + budgetMs)
    } catch (e) {
      if (e instanceof Timeout || e instanceof Cancelled) { if (e instanceof Cancelled) return null; break }
      throw e
    }
  }
  return last ? { evs: last, depth: used, exact } : null
}

export function mergeL3(fast: Decision, evs: ActionEV[], depth: number, exact: boolean, ms: number, i: DecisionInput): Decision {
  const best = evs.reduce((a, b) => (b.ev > a.ev ? b : a))
  const sorted = evs.map((e) => e.ev).sort((a, b) => b - a)
  const map: Record<string, number> = Object.fromEntries(evs.map((e) => [e.action, e.ev]))
  let rel = fast.reliability
  if (!exact) rel = worse(rel, 'ESTIMATED')
  if (best.action === 'SPLIT') rel = worse(rel, 'ESTIMATED')
  return {
    ...fast, action: i.shoeReliability === 'INVALID' ? 'INDETERMINATE' : best.action, level: 3, evs: map,
    gap: sorted.length > 1 ? sorted[0]! - sorted[1]! : Infinity, pWin: best.p_win, pLose: best.p_lose, pPush: best.p_push, pBust: best.p_bust,
    reliability: rel, exact, depth, ms: fast.ms + ms,
    explanation: `Composition-dependent EV: ${best.action} (${best.ev >= 0 ? '+' : ''}${best.ev.toFixed(4)}) vs reference ${fast.reference} (${(map[fast.reference] ?? NaN).toFixed(4)}).`,
    assumptions: [...fast.assumptions, `depth=${depth}${exact ? ' (exact for hit/double/stand)' : ' (truncated)'}`, ...(map.SPLIT !== undefined ? ['split EV: sub-hand independence approximation'] : [])],
  }
}
