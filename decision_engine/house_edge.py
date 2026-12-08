"""Exact expected value of one round from a given composition (CD-optimal play).

Used (a) as an independent cross-check of the simulator and (b) to derive
effects of removal for composition-dependent bet sizing."""
from __future__ import annotations
import numpy as np
from rule_profiles.profile import RuleProfile
from .ev import evaluate_actions, EVContext, blackjack_ev


def round_ev(rules: RuleProfile, counts10, depth: int = 6, take_insurance: bool = False) -> float:
    """EV per unit of a first-two-cards round, averaged over dealer upcard and player cards."""
    c0 = np.asarray(counts10, dtype=np.int64).copy()
    N = c0.sum(); total = 0.0
    for up in range(1, 11):
        pu = c0[up - 1] / N
        c1 = c0.copy(); c1[up - 1] -= 1
        ctx_cache = {}
        for a in range(1, 11):
            if c1[a - 1] <= 0: continue
            pa = c1[a - 1] / c1.sum()
            c2 = c1.copy(); c2[a - 1] -= 1
            for b in range(1, 11):
                if c2[b - 1] <= 0: continue
                pb = c2[b - 1] / c2.sum()
                c3 = c2.copy(); c3[b - 1] -= 1
                w = pu * pa * pb
                # dealer natural probability (hole card completes BJ)
                n3 = c3.sum()
                pbj = (c3[9] / n3 if up == 1 else (c3[0] / n3 if up == 10 else 0.0))
                if not rules.dealer_peek:
                    pbj = pbj  # ENHC: handled inside evaluate_actions via unconditional dealer dist
                player_bj = (a == 1 and b == 10) or (a == 10 and b == 1)
                if player_bj:
                    ev = rules.blackjack_payout * (1 - pbj)
                    total += w * ev
                    continue
                res = evaluate_actions(rules, [a, b], up, c3, depth=depth)
                best = max(x.ev for x in res)
                if rules.dealer_peek:
                    ev = (1 - pbj) * best - pbj * 1.0
                else:
                    ev = best    # ENHC EVs already include the dealer natural
                total += w * ev
    return float(total)
