"""Basic-strategy generator (Engine A).

Total-dependent strategy computed with the composition-dependent solver on the
FRESH shoe: for every hand class (hard / soft / pair) and dealer upcard we
average each action's EV over the two-card combinations that make the class,
weighted by their probability, then pick the best action.  Tables are cached as
JSON per rule profile, so Level-1 answers are O(1) dictionary lookups.
"""
from __future__ import annotations
import json, itertools
from pathlib import Path
import numpy as np
from rule_profiles.profile import RuleProfile
from .ev import EVContext, evaluate_actions, best_total

CACHE_DIR = Path(__file__).resolve().parent.parent / "models" / "strategies"
UPS = list(range(2, 11)) + [1]            # display order 2..10,A


def _fresh10(rules: RuleProfile) -> np.ndarray:
    c = np.full(10, 4 * rules.decks, dtype=np.int64)
    c[9] = 16 * rules.decks
    return c


def _combos(kind: str, total: int):
    """Yield (value list) two-card combos for a hand class."""
    if kind == "pair":
        yield [total, total]
    elif kind == "soft":      # total = soft total 13..20  -> A + (total-11)
        yield [1, total - 11]
    else:                     # hard non-pair
        for a in range(2, 10):
            b = total - a
            if a < b <= 10:
                yield [a, b]


def _weight(rules, hand, up, base):
    """Probability weight of drawing `hand` (two cards) given the upcard."""
    c = base.copy()
    c[up - 1] -= 1
    w = 1.0
    n = c.sum()
    for v in hand:
        w *= c[v - 1] / n
        c[v - 1] -= 1
        n -= 1
    return w * (2 if hand[0] != hand[1] else 1)


def compute_cell(rules: RuleProfile, kind: str, total: int, up: int, depth: int,
                 ctx: EVContext | None = None):
    base = _fresh10(rules)
    acc: dict[str, float] = {}
    wsum = 0.0
    for hand in _combos(kind, total):
        w = _weight(rules, hand, up, base)
        if w <= 0:
            continue
        c = base.copy()
        c[up - 1] -= 1
        for v in hand:
            c[v - 1] -= 1
        res = evaluate_actions(rules, hand, up, c, depth=depth, can_split=(kind == "pair"))
        for a in res:
            acc[a.action] = acc.get(a.action, 0.0) + float(w) * float(a.ev)
        wsum += float(w)
    return {k: v / wsum for k, v in acc.items()}


def _cell_job(args):
    rules_json, kind, tot, up, depth = args
    rules = RuleProfile.model_validate_json(rules_json)
    return (kind, tot, up, compute_cell(rules, kind, tot, up, depth))


def build_strategy(rules: RuleProfile, depth: int = 8, workers: int = 4) -> dict:
    from concurrent.futures import ProcessPoolExecutor
    jobs = [(rules.model_dump_json(), kind, tot, up, depth)
            for kind, rng in (("hard", range(5, 21)), ("soft", range(13, 21)), ("pair", range(1, 11)))
            for tot in rng for up in UPS]
    with ProcessPoolExecutor(workers) as ex:
        cells = list(ex.map(_cell_job, jobs, chunksize=8))
    table: dict[str, dict[str, str]] = {"hard": {}, "soft": {}, "pair": {}, "hard_nd": {}, "soft_nd": {}}
    evs: dict[str, dict] = {}
    for kind, tot, up, cell in cells:
        if not cell:
            continue
        key = f"{tot}"
        best = max(cell, key=cell.get)
        table[kind].setdefault(key, {})[str(up)] = best
        evs.setdefault(kind, {}).setdefault(key, {})[str(up)] = cell
        if kind != "pair":   # no-double table for 3+ card hands
            nd = {a: v for a, v in cell.items() if a in ("STAND", "HIT")}
            table[kind + "_nd"].setdefault(key, {})[str(up)] = max(nd, key=nd.get)
    return {"profile": json.loads(rules.model_dump_json()), "depth": depth,
            "table": table, "evs": evs}


def strategy_path(rules: RuleProfile) -> Path:
    import hashlib
    h = hashlib.sha1(rules.key().encode()).hexdigest()[:10]
    return CACHE_DIR / f"{rules.name.replace(':','-')}-{h}.json"


def load_or_build(rules: RuleProfile, depth: int = 8, rebuild: bool = False) -> dict:
    p = strategy_path(rules)
    if p.exists() and not rebuild:
        return json.loads(p.read_text())
    s = build_strategy(rules, depth)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(s))
    return s


class BasicStrategy:
    def __init__(self, rules: RuleProfile, depth: int = 8):
        self.rules = rules
        self.data = load_or_build(rules, depth)
        self.t = self.data["table"]

    def action(self, hand: list[int], up: int, *, first_decision: bool = True,
               can_split: bool = True, can_double: bool = True,
               can_surrender: bool = True) -> str:
        """Level-1 answer. hand = card values (A=1).

        `first_decision` means "exactly two cards" (also true for the two-card
        hands that follow a split).  When the tabulated action is not legal we fall
        back to the best HIT/STAND action for the hand's total, never blindly to HIT.
        """
        hard = sum(hand)
        ace = 1 in hand
        soft = ace and hard + 10 <= 21
        tot = hard + 10 if soft else hard
        u = str(up)
        if hard > 21 or tot >= 21 or (not soft and tot >= 17):
            return "STAND"
        two = len(hand) == 2 and first_decision

        def by_total(allow_double: bool) -> str:
            if soft and 13 <= tot <= 20:
                return (self.t["soft"] if allow_double else self.t["soft_nd"])[str(tot)][u]
            if soft:                      # soft 12 (A,A unsplit)
                return "HIT"
            key = str(min(max(tot, 5), 19))
            return (self.t["hard"] if allow_double else self.t["hard_nd"])[key][u]

        if two and can_split and hand[0] == hand[1]:
            a = self.t["pair"][str(hand[0])][u]
        else:
            a = by_total(two)
        if a == "SPLIT" and not can_split:
            a = by_total(two)
        if a == "DOUBLE" and not (two and can_double):
            a = by_total(False)
        if a == "SURRENDER" and not (two and can_surrender):
            a = by_total(False)
        return a
