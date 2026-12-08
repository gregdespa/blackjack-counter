/** Exact combinatorial side bets (mirrors sidebet_engine/core.py). Counts index = rank*4+suit. */
import { SUIT_COLOR } from './cards'

export interface SideBetResult {
  id: string
  probabilities: Record<string, number>
  pays: Record<string, number>
  pWin: number
  ev: number
  variance: number
  houseEdge: number
}

export const PP_PAYS = { mixed: 6, coloured: 12, perfect: 25 }
export const T3_PAYS = { flush: 5, straight: 10, three_of_a_kind: 30, straight_flush: 40, suited_trips: 100 }

function summarise(id: string, probs: Record<string, number>, pays: Record<string, number>): SideBetResult {
  let pWin = 0, ex = 0, ex2 = 0
  for (const k of Object.keys(probs)) { pWin += probs[k]!; ex += probs[k]! * pays[k]!; ex2 += probs[k]! * pays[k]! ** 2 }
  const ev = ex - (1 - pWin)
  ex2 += 1 - pWin
  return { id, probabilities: probs, pays, pWin, ev, variance: ex2 - ev * ev, houseEdge: -ev }
}

export function perfectPairsProbs(c: ArrayLike<number>): Record<string, number> {
  let n = 0
  for (let i = 0; i < 52; i++) n += c[i]!
  if (n < 2) return { mixed: 0, coloured: 0, perfect: 0 }
  const den = n * (n - 1)
  let perfect = 0, coloured = 0, mixed = 0
  for (let r = 0; r < 13; r++) {
    for (let s1 = 0; s1 < 4; s1++) {
      const a = c[r * 4 + s1]!
      perfect += a * (a - 1)
      for (let s2 = 0; s2 < 4; s2++) {
        if (s1 === s2) continue
        const t = a * c[r * 4 + s2]!
        if (SUIT_COLOR[s1] === SUIT_COLOR[s2]) coloured += t; else mixed += t
      }
    }
  }
  return { mixed: mixed / den, coloured: coloured / den, perfect: perfect / den }
}

export const perfectPairs = (c: ArrayLike<number>, pays: Record<string, number> = PP_PAYS): SideBetResult =>
  summarise('perfect_pairs', perfectPairsProbs(c), pays)

// ---- 21+3: priority categories 0 none,1 flush,2 straight,3 trips,4 straight flush,5 suited trips
const CATS = ['none', 'flush', 'straight', 'three_of_a_kind', 'straight_flush', 'suited_trips'] as const

function classify(a: number, b: number, c: number): number {
  const ra = a >> 2, rb = b >> 2, rc = c >> 2
  const suited = (a & 3) === (b & 3) && (b & 3) === (c & 3)
  const trips = ra === rb && rb === rc
  const seq = (x: number, y: number, z: number): boolean => {
    const mx = Math.max(x, y, z), mn = Math.min(x, y, z)
    return x !== y && y !== z && x !== z && mx - mn === 2
  }
  const lo = [ra + 1, rb + 1, rc + 1] as const
  const hi = lo.map((v) => (v === 1 ? 14 : v)) as unknown as [number, number, number]
  const straight = seq(...lo) || seq(...hi)
  if (trips && suited) return 5
  if (straight && suited) return 4
  if (trips) return 3
  if (straight) return 2
  return suited ? 1 : 0
}

let CAT: Uint8Array | null = null
function catTable(): Uint8Array {
  if (CAT) return CAT
  CAT = new Uint8Array(52 * 52 * 52)
  for (let a = 0; a < 52; a++) for (let b = 0; b < 52; b++) for (let c = 0; c < 52; c++) CAT[(a * 52 + b) * 52 + c] = classify(a, b, c)
  return CAT
}

export function twentyOnePlusThreeProbs(cnt: ArrayLike<number>): Record<string, number> {
  const table = catTable()
  let N = 0
  for (let i = 0; i < 52; i++) N += cnt[i]!
  const out = [0, 0, 0, 0, 0, 0]
  if (N < 3) return Object.fromEntries(CATS.slice(1).map((k) => [k, 0]))
  for (let a = 0; a < 52; a++) {
    const na = cnt[a]!
    if (!na) continue
    for (let b = 0; b < 52; b++) {
      const nb = cnt[b]! - (a === b ? 1 : 0)
      if (nb <= 0) continue
      const wab = na * nb
      const base = (a * 52 + b) * 52
      for (let c = 0; c < 52; c++) {
        const k = table[base + c]!
        if (!k) continue
        const nc = cnt[c]! - (c === a ? 1 : 0) - (c === b ? 1 : 0)
        if (nc > 0) out[k]! += wab * nc
      }
    }
  }
  const den = N * (N - 1) * (N - 2)
  return Object.fromEntries(CATS.slice(1).map((k, i) => [k, out[i + 1]! / den]))
}

export const twentyOnePlusThree = (c: ArrayLike<number>, pays: Record<string, number> = T3_PAYS): SideBetResult =>
  summarise('21+3', twentyOnePlusThreeProbs(c), pays)
