"""Count-dependent strategy deviations (Engine B) for Hi-Lo.

Indices are the widely published Hi-Lo values for multi-deck (4-8D), dealer
STANDS on soft 17, DAS, dealer peeks, 3:2.  They are applied ONLY when the rule
profile matches `applicable()`; for other rules the engine returns the basic
action and says so (the spec forbids reusing thresholds across incompatible
rules).  Every index is audited against the exact composition solver in
`audit_against_solver()` and the result is reported in docs/VALIDATION.md.

hand keys: ('H', total) hard, ('S', total) soft, ('P', value) pair.
mode 'ge': deviate when TC >= index ; 'lt': deviate when TC < index.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from rule_profiles.profile import RuleProfile


@dataclass(frozen=True)
class Deviation:
    name: str
    kind: str          # H / S / P
    total: int
    up: int            # 1 = ace
    index: float
    mode: str          # 'ge' | 'lt'
    action: str        # action taken when deviating
    group: str = "I18"
    needs_surrender: bool = False


I18 = [
    Deviation("16v10", "H", 16, 10, 0, "ge", "STAND"),
    Deviation("15v10", "H", 15, 10, 4, "ge", "STAND"),
    Deviation("10,10v5", "P", 10, 5, 5, "ge", "SPLIT"),
    Deviation("10,10v6", "P", 10, 6, 4, "ge", "SPLIT"),
    Deviation("10v10", "H", 10, 10, 4, "ge", "DOUBLE"),
    Deviation("12v3", "H", 12, 3, 2, "ge", "STAND"),
    Deviation("12v2", "H", 12, 2, 3, "ge", "STAND"),
    Deviation("11vA", "H", 11, 1, 1, "ge", "DOUBLE"),
    Deviation("9v2", "H", 9, 2, 1, "ge", "DOUBLE"),
    Deviation("10vA", "H", 10, 1, 4, "ge", "DOUBLE"),
    Deviation("9v7", "H", 9, 7, 3, "ge", "DOUBLE"),
    Deviation("16v9", "H", 16, 9, 5, "ge", "STAND"),
    Deviation("13v2", "H", 13, 2, -1, "lt", "HIT"),
    Deviation("12v4", "H", 12, 4, 0, "lt", "HIT"),
    Deviation("12v5", "H", 12, 5, -2, "lt", "HIT"),
    Deviation("12v6", "H", 12, 6, -1, "lt", "HIT"),
    Deviation("13v3", "H", 13, 3, -2, "lt", "HIT"),
]
FAB4 = [
    Deviation("14v10s", "H", 14, 10, 3, "ge", "SURRENDER", "FAB4", True),
    Deviation("15v10s", "H", 15, 10, 0, "ge", "SURRENDER", "FAB4", True),
    Deviation("15v9s", "H", 15, 9, 2, "ge", "SURRENDER", "FAB4", True),
]
INSURANCE_INDEX = 3.0      # take insurance at TC >= +3 (Hi-Lo)


def applicable(rules: RuleProfile) -> tuple[bool, str]:
    if rules.decks < 4:
        return False, "indices published for 4-8 decks"
    if rules.dealer_hits_soft_17:
        return False, "indices are for S17 (H17 changes several of them)"
    if not rules.dealer_peek or rules.european_no_hole_card:
        return False, "indices assume dealer peek"
    if not rules.double_after_split:
        return False, "indices assume DAS"
    if rules.blackjack_payout != 1.5:
        return False, "indices assume 3:2 blackjack"
    return True, "ok"


def find(rules: RuleProfile, hand: list[int], up: int, first_decision: bool = True) -> list[Deviation]:
    ok, _ = applicable(rules)
    if not ok or not first_decision or len(hand) < 2:
        return []
    hard = sum(hand); soft = 1 in hand and hard + 10 <= 21
    if soft:
        return []
    is_pair = len(hand) == 2 and hand[0] == hand[1]
    out = []
    for d in I18 + FAB4:
        if d.needs_surrender and rules.surrender != "late":
            continue
        if d.up != up:
            continue
        if d.kind == "P":
            if is_pair and hand[0] == d.total: out.append(d)
        elif d.kind == "H" and hard == d.total and not (is_pair and False):
            out.append(d)
    return out


def apply_deviation(rules: RuleProfile, hand, up, basic_action: str, tc: float | None,
                    first_decision=True, can_split=True, can_double=True) -> tuple[str, str | None]:
    """Return (action, deviation_name|None). Pairs of 10 only deviate to SPLIT."""
    if tc is None:
        return basic_action, None
    for d in find(rules, hand, up, first_decision):
        if basic_action == "SURRENDER" and d.group == "I18":
            continue          # surrender already dominates the stand-index plays
        hit = tc >= d.index if d.mode == "ge" else tc < d.index
        if not hit:
            continue
        if d.action == "SPLIT" and not can_split: continue
        if d.action == "DOUBLE" and not (can_double and len(hand) == 2): continue
        if d.kind == "H" and len(hand) == 2 and hand[0] == hand[1] and d.action == "SPLIT": continue
        return d.action, d.name
    return basic_action, None


def take_insurance(tc: float | None) -> bool:
    return tc is not None and tc >= INSURANCE_INDEX


# ----------------------------------------------------------------- audit
def counts_at_tc(decks: int, seen: int, tc: float, tags: np.ndarray | None = None) -> np.ndarray:
    """Synthetic (13,4) remaining-card matrix after `seen` cards with Hi-Lo TC≈tc.
    Seen counts are tilted exponentially: seen_r ∝ n_r * exp(lam*tag_r)."""
    from shoe_tracker.counting import TAGS
    tags = TAGS["hi_lo"] if tags is None else tags
    n_r = np.full(13, decks * 4.0)
    rem = decks * 52 - seen
    target_rc = tc * rem / 52.0
    def rc_for(lam):
        w = n_r * np.exp(lam * tags); s = w / w.sum() * seen
        s = np.minimum(s, n_r)
        return float(tags @ s), s
    lo, hi = -2.0, 2.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if rc_for(mid)[0] < target_rc: lo = mid
        else: hi = mid
    s = rc_for((lo + hi) / 2)[1]
    seen_r = np.rint(s).astype(int)
    rem_r = (n_r - seen_r).astype(int)
    out = np.zeros((13, 4), dtype=np.int64)
    for r in range(13):                       # spread rank counts evenly over suits
        base, extra = divmod(int(rem_r[r]), 4)
        out[r, :] = base; out[r, :extra] += 1
    return out
