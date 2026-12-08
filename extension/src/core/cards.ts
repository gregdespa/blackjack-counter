/** Shared card encoding: rank 0..12 = A,2..10,J,Q,K ; suit 0..3 = S,H,C,D ; id = rank*4+suit. */
export const RANKS = ['A', '2', '3', '4', '5', '6', '7', '8', '9', '10', 'J', 'Q', 'K'] as const
export const SUITS = ['S', 'H', 'C', 'D'] as const
export const SUIT_SYMBOLS = ['♠', '♥', '♣', '♦'] as const
export const SUIT_COLOR = [0, 1, 0, 1] as const // 0 black, 1 red
export const RANK_VALUE = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10] as const

export const cardId = (rank: number, suit: number): number => rank * 4 + suit
export const rankOf = (id: number): number => id >> 2
export const suitOf = (id: number): number => id & 3
export const valueOf = (rank: number): number => RANK_VALUE[rank]!
export const cardStr = (id: number): string => RANKS[rankOf(id)] + SUIT_SYMBOLS[suitOf(id)]

export type Counts10 = number[]
export type Counts52 = Int16Array

export function freshCounts(decks: number): Counts52 {
  return new Int16Array(52).fill(decks)
}

/** Remaining cards aggregated by blackjack value 1..10 (index v-1). */
export function valueCounts10(c: ArrayLike<number>): Counts10 {
  const out = new Array<number>(10).fill(0)
  for (let r = 0; r < 13; r++) {
    const v = RANK_VALUE[r]! - 1
    for (let s = 0; s < 4; s++) out[v]! += c[r * 4 + s]!
  }
  return out
}
