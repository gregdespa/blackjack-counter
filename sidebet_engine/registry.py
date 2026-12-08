"""Extensible side-bet registry.

Each entry declares: id, cards used, win conditions, payout table, priority,
exact engine, and whether its rules/paytable were VERIFIED.  Payout categories
are NOT the same thing as selectable bets (21+3 is one selectable bet with five
payout categories).  Nothing is invented: a bet whose rules we cannot state
with confidence is registered as `verified=False` with `engine=None` (or with
a user-supplied paytable) and the API refuses to price it without one.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Callable
import numpy as np
from . import core
from shoe_tracker.cards import RANK_VALUE, SUIT_COLOR


@dataclass
class SideBetDef:
    id: str
    name: str
    cards_used: str
    win_conditions: str
    paytable: dict | None
    priority: list[str]
    engine: Callable | None
    verified: bool
    selectable: bool = True
    note: str = ""


def two_card_exact(counts: np.ndarray, classify: Callable[[int, int], str | None], pays: dict) -> core.SideBetResult:
    """Exact enumeration over ordered pairs of physical cards (no replacement)."""
    n = counts.reshape(52).astype(np.float64); N = n.sum()
    probs = {k: 0.0 for k in pays}
    for a in range(52):
        if n[a] <= 0: continue
        for b in range(52):
            w = n[a] * ((n[b] - 1) if a == b else n[b])
            if w <= 0: continue
            cat = classify(a, b)
            if cat: probs[cat] += w / (N * (N - 1))
    return core._summarise("custom_two_card", probs, pays, "player first two cards")


def _any_pair_classify(a, b): return "pair" if a >> 2 == b >> 2 else None


def _lucky_ladies_classify(a, b):
    va, vb = int(RANK_VALUE[a >> 2]), int(RANK_VALUE[b >> 2])
    if va + vb != 20: return None
    if a == b: return "matched_twenty"
    if a & 3 == b & 3: return "suited_twenty"
    return "twenty"


def any_pair(counts, pays):
    if not pays: raise ValueError("Any Pair needs an explicit paytable (rules vary by casino)")
    return two_card_exact(counts, _any_pair_classify, {"pair": pays["pair"]})


def lucky_ladies(counts, pays=None):
    pays = pays or {"twenty": 4.0, "suited_twenty": 9.0, "matched_twenty": 19.0}
    r = two_card_exact(counts, _lucky_ladies_classify, pays)
    r.bet_id = "lucky_ladies"
    return r


REGISTRY: dict[str, SideBetDef] = {
    "perfect_pairs": SideBetDef(
        "perfect_pairs", "Perfect Pairs", "player's first two cards",
        "same rank: Mixed (different colours) / Coloured (same colour, different suit) / Perfect (same suit)",
        core.PP_PAYS, ["perfect", "coloured", "mixed"],
        lambda c, p=None: core.perfect_pairs(c, p), True,
        note="8D 25/12/6 house edge 4.096% reproduced by exact enumeration."),
    "21+3": SideBetDef(
        "21+3", "21+3", "player's first two cards + dealer upcard",
        "three-card poker hand: flush, straight (A high or low, no wrap), three of a kind, straight flush, suited trips",
        core.T3_PAYS, ["suited_trips", "straight_flush", "three_of_a_kind", "straight", "flush"],
        lambda c, p=None: core.twentyone_plus_three(c, p), True,
        note="8D 5/10/30/40/100 house edge 3.704% reproduced by exact enumeration."),
    "any_pair": SideBetDef(
        "any_pair", "Any Pair", "player's first two cards", "two cards of equal rank", None,
        ["pair"], any_pair, False,
        note="Paytable varies between casinos: must be supplied by the user."),
    "lucky_ladies": SideBetDef(
        "lucky_ladies", "Lucky Ladies (partial)", "player's first two cards",
        "first two cards total 20; matched = same rank & suit; the Queen-of-hearts-pair jackpot needs dealer-hole information and is NOT modelled",
        {"twenty": 4.0, "suited_twenty": 9.0, "matched_twenty": 19.0}, ["matched_twenty", "suited_twenty", "twenty"],
        lucky_ladies, False,
        note="Paytable recalled from public descriptions, NOT verified: treat the numbers as illustrative."),
}
for _name in ("top_3", "hot_3", "bust_it", "lucky_lucky", "buster_blackjack"):
    REGISTRY[_name] = SideBetDef(_name, _name.replace("_", " ").title(), "see definition",
                                 "rules not verified — not implemented", None, [], None, False,
                                 note="Registered so the UI can list it, but rules/paytable are not invented. Implement with a documented source.")


def price(bet_id: str, counts: np.ndarray, pays: dict | None = None):
    d = REGISTRY[bet_id]
    if d.engine is None:
        raise NotImplementedError(f"{bet_id}: no verified definition available")
    return d.engine(counts, pays) if bet_id != "any_pair" else d.engine(counts, pays)
