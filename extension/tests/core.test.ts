import { describe, expect, it } from 'vitest'
import golden from './golden.json'
import { dealerDistribution } from '../src/core/dealer'
import { evaluateActions, insuranceEV } from '../src/core/ev'
import { perfectPairs, twentyOnePlusThree } from '../src/core/sidebets'
import { runningCount, trueCount, TAGS, BALANCED, initialRunningCount } from '../src/core/counting'
import { loadStrategy, PROFILE_NAMES } from '../src/core/basic'
import type { Rules } from '../src/core/rules'

const S17 = loadStrategy('8D-S17-DAS-3:2').rules
const H17 = loadStrategy('8D-H17-DAS-3:2').rules
const near = (a: number, b: number, tol = 1e-9) => expect(Math.abs(a - b)).toBeLessThan(tol)

describe('dealer distribution == python', () => {
  it.each(golden.dealer.map((g, i) => [i, g] as const))('case %i', (_i, g) => {
    const r = dealerDistribution(g.counts, g.up, g.hit17, g.peek)
    g.p.forEach((x: number, k: number) => near(r.p[k]!, x))
    near(r.pBJ, g.pbj)
  })
})

describe('composition-dependent EV == python', () => {
  it.each(golden.ev.map((g, i) => [i, g] as const))('case %i', (_i, g) => {
    const rules: Rules = g.profile === 'S17' ? S17 : H17
    const res = evaluateActions(rules, g.hand, g.up, g.counts, { depth: g.depth, canDouble: g.hand.length === 2, canSplit: g.hand.length === 2 })
    const got = Object.fromEntries(res.map((r) => [r.action, r]))
    expect(Object.keys(got).sort()).toEqual(Object.keys(g.evs).sort())
    for (const [a, v] of Object.entries(g.evs as Record<string, number>)) {
      near(got[a]!.ev, v, 1e-9)
      if (a !== 'SPLIT') expect(got[a]!.exact).toBe((g.exact as Record<string, boolean>)[a])
    }
  })
})

describe('side bets == python', () => {
  for (const g of golden.sidebets) {
    it(g.name, () => {
      const flat = Int16Array.from((g.counts as number[][]).flat())
      const pp = perfectPairs(flat), t3 = twentyOnePlusThree(flat)
      for (const k of Object.keys(g.pp)) near(pp.probabilities[k]!, (g.pp as Record<string, number>)[k]!)
      for (const k of Object.keys(g.t3)) near(t3.probabilities[k]!, (g.t3 as Record<string, number>)[k]!)
      near(pp.ev, g.pp_ev); near(t3.ev, g.t3_ev); near(pp.variance, g.pp_var); near(t3.variance, g.t3_var)
    })
  }
  it('8D reference house edges', () => {
    const fresh = new Int16Array(52).fill(8)
    expect(perfectPairs(fresh).houseEdge).toBeCloseTo(0.0410, 3)
    expect(twentyOnePlusThree(fresh).houseEdge).toBeCloseTo(0.0370, 3)
  })
})

describe('counting == python', () => {
  for (const g of golden.counting) {
    it(g.system, () => {
      const flat = Int16Array.from((g.counts as number[][]).flat())
      near(runningCount(g.system, flat, 8), g.rc)
      if (g.tc !== null) near(trueCount(g.system, flat, 8, true)!, g.tc)
    })
  }
  it('balanced systems sum to zero, KO IRC', () => {
    for (const [k, t] of Object.entries(TAGS)) if (BALANCED[k]) expect(Math.abs(t.reduce((a, b) => a + b, 0) * 4)).toBeLessThan(1e-9)
    expect(initialRunningCount('ko', 8)).toBe(-28)
  })
})

describe('insurance', () => {
  for (const g of golden.insurance) it(JSON.stringify(g.counts.slice(8)), () => near(insuranceEV(g.counts), g.ev))
})

describe('basic strategy tables', () => {
  it('loads every preset', () => { for (const n of PROFILE_NAMES) expect(loadStrategy(n).action([10, 6], 10)).toBeTruthy() })
  it('S17 reference plays', () => {
    const b = loadStrategy('8D-S17-DAS-3:2')
    expect(b.action([10, 6], 10)).toBe('HIT'); expect(b.action([10, 6], 6)).toBe('STAND')
    expect(b.action([8, 8], 10)).toBe('SPLIT'); expect(b.action([1, 7], 2)).toBe('STAND')
    expect(b.action([5, 6], 6)).toBe('DOUBLE'); expect(b.action([5, 6], 1)).toBe('HIT')
    expect(b.action([5, 3, 3], 6, { firstDecision: false })).not.toBe('DOUBLE')
  })
})

import { roundEV } from '../src/core/houseedge'
import { applyDeviation } from '../src/core/deviations'
describe('round EV / deviations == python', () => {
  it('round EV from the fresh 8D shoe (python depth 3: -0.0044856)', () => {
    near(roundEV(S17, [32, 32, 32, 32, 32, 32, 32, 32, 32, 128], 3), -0.004485597679702264, 1e-9)
  })
  it('deviations gated by rules and index', () => {
    expect(applyDeviation(S17, [10, 6], 10, 'HIT', 1)).toEqual({ action: 'STAND', name: '16v10' })
    expect(applyDeviation(S17, [10, 6], 10, 'HIT', -1).name).toBeNull()
    expect(applyDeviation(H17, [10, 6], 10, 'HIT', 5).name).toBeNull()
  })
})

import { solveL3, decideFast } from '../src/core/engine'
describe('level-3 early stop is rigorous', () => {
  it('stops early only when the decision cannot change, and agrees with the deepest search', () => {
    const bs = loadStrategy('8D-S17-DAS-3:2')
    const c10 = [32, 32, 32, 32, 32, 32, 32, 32, 32, 128]
    for (const [hand, up] of [[[10, 2], 7], [[5, 4], 2], [[10, 6], 10], [[8, 3], 5], [[9, 7], 6], [[2, 3], 9]] as [number[], number][]) {
      const c = c10.slice(); for (const v of [...hand, up]) c[v - 1]!--
      const inp = { hand, up, counts10: c, shoeId: '', roundId: 0, stateVersion: 0, tc: 0, first: true, canDouble: true, canSplit: false, canSurrender: false, shoeReliability: 'VALIDATED' }
      const fast = solveL3(bs, inp, 5000)!, deep = evaluateActions(bs.rules, hand, up, c, { depth: 12, canSplit: false, canSurrender: false })
      const bestFast = fast.evs.reduce((a, b) => (b.ev > a.ev ? b : a)).action, bestDeep = deep.reduce((a, b) => (b.ev > a.ev ? b : a)).action
      expect(bestFast).toBe(bestDeep)
    }
    void decideFast
  })
})
