/** Hi-Lo index plays (I18 + Fab 4) — only applied when the rule profile is compatible (see Python deviations.py). */
import type { Rules } from './rules'

interface Dev { name: string; total: number; up: number; index: number; mode: 'ge' | 'lt'; action: string; group: 'I18' | 'FAB4'; pair?: boolean; surrender?: boolean }
const D = (name: string, total: number, up: number, index: number, mode: 'ge' | 'lt', action: string, extra: Partial<Dev> = {}): Dev => ({ name, total, up, index, mode, action, group: 'I18', ...extra })

export const DEVIATIONS: Dev[] = [
  D('16v10', 16, 10, 0, 'ge', 'STAND'), D('15v10', 15, 10, 4, 'ge', 'STAND'),
  D('10,10v5', 10, 5, 5, 'ge', 'SPLIT', { pair: true }), D('10,10v6', 10, 6, 4, 'ge', 'SPLIT', { pair: true }),
  D('10v10', 10, 10, 4, 'ge', 'DOUBLE'), D('12v3', 12, 3, 2, 'ge', 'STAND'), D('12v2', 12, 2, 3, 'ge', 'STAND'),
  D('11vA', 11, 1, 1, 'ge', 'DOUBLE'), D('9v2', 9, 2, 1, 'ge', 'DOUBLE'), D('10vA', 10, 1, 4, 'ge', 'DOUBLE'),
  D('9v7', 9, 7, 3, 'ge', 'DOUBLE'), D('16v9', 16, 9, 5, 'ge', 'STAND'),
  D('13v2', 13, 2, -1, 'lt', 'HIT'), D('12v4', 12, 4, 0, 'lt', 'HIT'), D('12v5', 12, 5, -2, 'lt', 'HIT'),
  D('12v6', 12, 6, -1, 'lt', 'HIT'), D('13v3', 13, 3, -2, 'lt', 'HIT'),
  D('14v10s', 14, 10, 3, 'ge', 'SURRENDER', { group: 'FAB4', surrender: true }),
  D('15v10s', 15, 10, 0, 'ge', 'SURRENDER', { group: 'FAB4', surrender: true }),
  D('15v9s', 15, 9, 2, 'ge', 'SURRENDER', { group: 'FAB4', surrender: true }),
]
export const INSURANCE_INDEX = 3

export function applicable(r: Rules): { ok: boolean; why: string } {
  if (r.decks < 4) return { ok: false, why: 'indices published for 4-8 decks' }
  if (r.dealer_hits_soft_17) return { ok: false, why: 'indices are for S17' }
  if (!r.dealer_peek || r.european_no_hole_card) return { ok: false, why: 'indices assume dealer peek' }
  if (!r.double_after_split) return { ok: false, why: 'indices assume DAS' }
  if (r.blackjack_payout !== 1.5) return { ok: false, why: 'indices assume 3:2 blackjack' }
  return { ok: true, why: 'ok' }
}

export function applyDeviation(r: Rules, hand: number[], up: number, basic: string, tc: number | null,
  o: { first?: boolean; canSplit?: boolean; canDouble?: boolean } = {}): { action: string; name: string | null } {
  if (tc === null || !(o.first ?? true) || hand.length < 2 || !applicable(r).ok) return { action: basic, name: null }
  const hard = hand.reduce((a, b) => a + b, 0)
  if (hand.includes(1) && hard + 10 <= 21) return { action: basic, name: null }
  const isPair = hand.length === 2 && hand[0] === hand[1]
  for (const d of DEVIATIONS) {
    if (d.up !== up) continue
    if (d.surrender && r.surrender !== 'late') continue
    if (d.pair ? !(isPair && hand[0] === d.total) : hard !== d.total) continue
    if (basic === 'SURRENDER' && d.group === 'I18') continue
    if (!(d.mode === 'ge' ? tc >= d.index : tc < d.index)) continue
    if (d.action === 'SPLIT' && !(o.canSplit ?? true)) continue
    if (d.action === 'DOUBLE' && !((o.canDouble ?? true) && hand.length === 2)) continue
    return { action: d.action, name: d.name }
  }
  return { action: basic, name: null }
}
export const takeInsurance = (tc: number | null): boolean => tc !== null && tc >= INSURANCE_INDEX
