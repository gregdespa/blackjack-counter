export type Reliability = 'VALIDATED' | 'ESTIMATED' | 'DEGRADED' | 'INDETERMINATE' | 'INVALID'
const ORDER: Reliability[] = ['VALIDATED', 'ESTIMATED', 'DEGRADED', 'INDETERMINATE', 'INVALID']
export const worst = (...l: Reliability[]): Reliability => l.reduce((a, b) => (ORDER.indexOf(b) > ORDER.indexOf(a) ? b : a))

export interface Assessment { level: Reliability; reasons: string[]; flags: string[] }

export interface AssessInput {
  state: string; origin: 'full' | 'partial'; observed: number; nUnknown: number
  assumedDealtBefore: number | null; lowConfCards: number; impossible?: boolean
  streamGap?: boolean; stale?: boolean; doubleCount?: boolean; totalCards: number
}

/** A high vision confidence never upgrades the level: only a fully observed shoe can be VALIDATED. */
export function assessShoe(i: AssessInput): Assessment {
  let lvl: Reliability = 'VALIDATED'
  const reasons: string[] = [], flags: string[] = []
  const down = (l: Reliability, why: string, flag?: string): void => { lvl = worst(lvl, l); reasons.push(why); if (flag) flags.push(flag) }
  if (i.impossible || i.state === 'TRACKING_INVALID') down('INVALID', 'impossible composition or tracking invalidated', 'IMPOSSIBLE_CARD')
  if (i.stale) down('DEGRADED', 'result computed on an outdated state', 'STALE_RESULT')
  if (i.state === 'SHOE_UNKNOWN' || i.origin === 'partial') {
    if (i.assumedDealtBefore === null) down('INDETERMINATE', 'session started mid-shoe: composition unknown', 'MID_SHOE_START')
    else down('ESTIMATED', 'mid-shoe start with user-estimated dealt count', 'MID_SHOE_START')
  }
  if (i.state === 'SHUFFLE_SUSPECTED') down('ESTIMATED', 'possible shuffle not confirmed', 'SHOE_CHANGE_UNCONFIRMED')
  if (i.state === 'SHUFFLE_IN_PROGRESS' || i.state === 'SHOE_CHANGE_PENDING') down('INDETERMINATE', 'shuffle in progress: composition about to be replaced', 'SHOE_CHANGE_UNCONFIRMED')
  if (i.nUnknown > 0) {
    const frac = i.nUnknown / Math.max(i.totalCards, 1)
    if (i.nUnknown <= 3 && frac < 0.01) down('ESTIMATED', `${i.nUnknown} unobserved dealt card(s)`, 'MISSED_CARD')
    else down('DEGRADED', `${i.nUnknown} unobserved dealt cards (${(frac * 100).toFixed(1)}% of shoe)`, 'MISSED_CARD')
  }
  if (i.lowConfCards > 0) down('ESTIMATED', `${i.lowConfCards} low-confidence card reading(s)`, 'UNCERTAIN_CARD')
  if (i.doubleCount) down('DEGRADED', 'possible double count', 'DOUBLE_COUNT')
  if (i.streamGap) down('DEGRADED', 'video stream interrupted', 'STREAM_GAP')
  return { level: lvl, reasons, flags }
}
