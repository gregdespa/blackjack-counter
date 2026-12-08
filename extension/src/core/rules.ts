export interface Rules {
  name: string
  decks: number
  blackjack_payout: number
  dealer_hits_soft_17: boolean
  double_after_split: boolean
  double_restriction: 'any' | '9-11' | '10-11'
  max_split_hands: number
  resplit_aces: boolean
  hit_split_aces: boolean
  surrender: 'none' | 'late'
  insurance: boolean
  even_money: boolean
  european_no_hole_card: boolean
  enhc_original_bet_only: boolean
  dealer_peek: boolean
  max_seats: number
  penetration: number
  sidebet_pays: {
    perfect_pairs: Record<string, number>
    twentyone_plus_three: Record<string, number>
  }
}
