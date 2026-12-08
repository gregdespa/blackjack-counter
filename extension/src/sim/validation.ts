/** VALIDATOR-ONLY: the single place (besides tests) that may read the simulator's hidden ground truth. */
import { __truthForValidation, type Table } from './table'

export function compareToTruth(t: Table, believed: ArrayLike<number>): { mismatch: number; truthRemaining: number } {
  const truth = __truthForValidation(t)
  const seen = new Int16Array(52).fill(t.rules.decks)
  const shown = t.phase === 'PLAYER' ? truth.pos - 1 : truth.pos          // the dealer hole card is not yet shown during play
  for (let i = 0; i < shown; i++) seen[truth.shoe[i]!]!--
  let mismatch = 0, rem = 0
  for (let i = 0; i < 52; i++) { mismatch += Math.abs(seen[i]! - believed[i]!); rem += seen[i]! }
  return { mismatch, truthRemaining: rem }
}
