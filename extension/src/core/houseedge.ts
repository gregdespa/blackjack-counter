/** EV of one round from a composition under composition-dependent optimal play (mirrors decision_engine/house_edge.py). */
import { evaluateActions, EVContext } from './ev'
import type { Rules } from './rules'

export function roundEV(rules: Rules, c0: number[], depth = 3, cancel?: () => boolean): number {
  const N = c0.reduce((a, b) => a + b, 0)
  let total = 0
  for (let up = 1; up <= 10; up++) {
    const pu = c0[up - 1]! / N
    const c1 = c0.slice(); c1[up - 1]!--
    const n1 = N - 1
    for (let a = 1; a <= 10; a++) {
      if (c1[a - 1]! <= 0) continue
      const pa = c1[a - 1]! / n1
      const c2 = c1.slice(); c2[a - 1]!--
      for (let b = 1; b <= 10; b++) {
        if (c2[b - 1]! <= 0) continue
        if (cancel?.()) throw new Error('cancelled')
        const pb = c2[b - 1]! / (n1 - 1)
        const c3 = c2.slice(); c3[b - 1]!--
        const w = pu * pa * pb
        const n3 = n1 - 2
        const pbj = up === 1 ? c3[9]! / n3 : up === 10 ? c3[0]! / n3 : 0
        if ((a === 1 && b === 10) || (a === 10 && b === 1)) { total += w * rules.blackjack_payout * (1 - pbj); continue }
        const res = evaluateActions(rules, [a, b], up, c3, { depth, ctx: new EVContext(rules, up) })
        const best = Math.max(...res.map((r) => r.ev))
        total += w * (rules.dealer_peek ? (1 - pbj) * best - pbj : best)
      }
    }
  }
  return total
}
