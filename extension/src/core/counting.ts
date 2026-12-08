//            A   2   3   4   5   6   7   8   9  10   J   Q   K
export const TAGS: Record<string, number[]> = {
  hi_lo: [-1, 1, 1, 1, 1, 1, 0, 0, 0, -1, -1, -1, -1],
  ko: [-1, 1, 1, 1, 1, 1, 1, 0, 0, -1, -1, -1, -1],
  hi_opt_1: [0, 0, 1, 1, 1, 1, 0, 0, 0, -1, -1, -1, -1],
  hi_opt_2: [0, 1, 1, 2, 2, 1, 1, 0, 0, -2, -2, -2, -2],
  omega_2: [0, 1, 1, 2, 2, 2, 1, 0, -1, -2, -2, -2, -2],
  wong_halves: [-1, 0.5, 1, 1, 1.5, 1, 0.5, 0, -0.5, -1, -1, -1, -1],
  zen: [-1, 1, 1, 2, 2, 2, 1, 0, 0, -2, -2, -2, -2],
}
export const BALANCED: Record<string, boolean> = Object.fromEntries(Object.keys(TAGS).map((k) => [k, k !== 'ko']))

export const initialRunningCount = (system: string, decks: number): number => (system === 'ko' ? -4 * (decks - 1) : 0)

export function runningCount(system: string, counts: ArrayLike<number>, decks: number): number {
  const tag = TAGS[system]!
  let rc = initialRunningCount(system, decks)
  for (let r = 0; r < 13; r++) {
    let remaining = 0
    for (let s = 0; s < 4; s++) remaining += counts[r * 4 + s]!
    rc += tag[r]! * (decks * 4 - remaining)
  }
  return rc
}

export function decksRemaining(remaining: number, roundHalfDeck: boolean): number {
  const d = remaining / 52
  return roundHalfDeck ? Math.max(Math.round(d * 2) / 2, 0.5) : Math.max(d, 1e-9)
}

export function trueCount(system: string, counts: ArrayLike<number>, decks: number, roundHalf = true): number | null {
  if (!BALANCED[system]) return null
  let rem = 0
  for (let i = 0; i < 52; i++) rem += counts[i]!
  return runningCount(system, counts, decks) / decksRemaining(rem, roundHalf)
}

/** Std-dev of the RC error caused by `nUnknown` unobserved dealt cards. */
export function countStd(system: string, counts: ArrayLike<number>, nUnknown: number): number {
  const rc = new Array<number>(13).fill(0)
  let n = 0
  for (let r = 0; r < 13; r++) for (let s = 0; s < 4; s++) { rc[r]! += counts[r * 4 + s]!; n += counts[r * 4 + s]! }
  if (n <= 1 || nUnknown <= 0) return 0
  const tag = TAGS[system]!
  let m1 = 0, m2 = 0
  for (let r = 0; r < 13; r++) { const p = rc[r]! / n; m1 += p * tag[r]!; m2 += p * tag[r]! * tag[r]! }
  const fpc = (n - nUnknown) / Math.max(n - 1, 1)
  return Math.sqrt(Math.max((m2 - m1 * m1) * nUnknown * fpc, 0))
}

export function allSystems(counts: ArrayLike<number>, decks: number, nUnknown = 0) {
  const out: Record<string, { running: number; true: number | null; true_exact: number | null; rc_std: number }> = {}
  for (const k of Object.keys(TAGS)) {
    out[k] = { running: runningCount(k, counts, decks), true: trueCount(k, counts, decks, true), true_exact: trueCount(k, counts, decks, false), rc_std: countStd(k, counts, nUnknown) }
  }
  return out
}
