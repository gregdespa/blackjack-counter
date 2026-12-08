"""Audit every published index against the exact composition solver."""
from __future__ import annotations
import json, sys
import numpy as np
from rule_profiles.profile import RuleProfile
from .deviations import I18, FAB4, counts_at_tc, applicable
from .ev import evaluate_actions
from .basic import BasicStrategy
from shoe_tracker.cards import RANK_VALUE

REP = {  # representative two-card hands per hard total
    9: [4, 5], 10: [4, 6], 11: [5, 6], 12: [10, 2], 13: [10, 3], 14: [10, 4], 15: [10, 5], 16: [10, 6]}

def counts10_from(mat, hand, up):
    c = np.zeros(10, dtype=np.int64)
    np.add.at(c, RANK_VALUE - 1, mat.sum(axis=1))
    for v in hand + [up]: c[v - 1] -= 1
    return c

def best(rules, hand, up, mat, depth=6):
    res = evaluate_actions(rules, hand, up, counts10_from(mat, hand, up), depth=depth)
    return max(res, key=lambda a: a.ev).action

def run(rules: RuleProfile, seen=208, margin=2.5, group="I18"):
    bs = BasicStrategy(rules); rows = []
    for d in (I18 if group == "I18" else FAB4):
        if d.needs_surrender and rules.surrender != "late": continue
        hand = [d.total // 2, d.total // 2] if d.kind == "P" else REP[d.total]
        if d.kind == "P": hand = [10, 10]
        base = bs.action(hand, d.up)
        lo, hi = d.index - margin, d.index + margin
        a_lo = best(rules, hand, d.up, counts_at_tc(rules.decks, seen, lo))
        a_hi = best(rules, hand, d.up, counts_at_tc(rules.decks, seen, hi))
        if d.mode == "ge":
            ok = (a_hi == d.action) and (a_lo != d.action)
        else:
            ok = (a_lo == d.action) and (a_hi != d.action)
        rows.append({"name": d.name, "index": d.index, "mode": d.mode, "deviation": d.action,
                     "basic": base, "solver_at_low_tc": a_lo, "solver_at_high_tc": a_hi, "agree": bool(ok)})
    return rows

if __name__ == "__main__":
    rows = run(RuleProfile(), group="I18") + run(RuleProfile(surrender="late"), group="FAB4")
    print(json.dumps(rows, indent=1))
    print(sum(r["agree"] for r in rows), "/", len(rows), "agree", file=sys.stderr)
