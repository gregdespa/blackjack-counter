/** Exact dealer outcome distribution, drawing WITHOUT replacement. Mirrors decision_engine/dealer.py. */
export interface DealerDist { p: Float64Array; pBJ: number } // p = [17,18,19,20,21,bust]

export function dealerDistribution(counts10: ArrayLike<number>, up: number, hitS17: boolean, peek: boolean): DealerDist {
  const counts = Int32Array.from(counts10 as ArrayLike<number>)
  const out = new Float64Array(7)
  let nleft = 0
  for (let i = 0; i < 10; i++) nleft += counts[i]!
  if (nleft <= 0) return { p: out.slice(0, 6), pBJ: 0 }

  const rec = (n: number, hard: number, ace: boolean, ncards: number, prob: number): void => {
    for (let v = 1; v <= 10; v++) {
      const c = counts[v - 1]!
      if (c <= 0) continue
      const p = (prob * c) / n
      const h = hard + v
      const a = ace || v === 1
      const nc = ncards + 1
      if (h > 21) { out[5]! += p; continue }
      const soft = a && h + 10 <= 21
      const best = soft ? h + 10 : h
      if (nc === 2 && best === 21) { out[6]! += p; continue }
      if (best > 17 || (best === 17 && !(soft && hitS17))) { out[best - 17]! += p; continue }
      counts[v - 1]!--
      rec(n - 1, h, a, nc, p)
      counts[v - 1]!++
    }
  }
  rec(nleft, up, up === 1, 1, 1)
  const pBJ = out[6]!
  const p = out.slice(0, 6)
  if (peek && pBJ < 1) for (let i = 0; i < 6; i++) p[i]! /= 1 - pBJ
  return { p, pBJ }
}
