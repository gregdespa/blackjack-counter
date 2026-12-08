"""Composition-dependent expected value solver (Engine C).

Unit convention: every EV is expressed per ONE initial unit of stake and
includes extra money committed by doubles / splits.  When the dealer peeks,
EVs are conditional on the dealer NOT holding a natural (the player only acts
in that case).  Vector layout: [ev, p_win, p_lose, p_push, p_bust].

Modelling notes (documented limitations):
  * hit / double / stand are exact (draws without replacement, memoised on the
    multiset of remaining cards) up to `depth` further hits; deeper nodes fall
    back to "stand" and mark the result inexact.
  * split uses an independence approximation between the sub-hands (the second
    hand is evaluated on the composition left after BOTH pair cards, not after
    the first hand's draws).  Monte Carlo (Level 4) is used to audit it.
  * pairs are identified by blackjack value (any two ten-valued cards may split).
"""
from __future__ import annotations
import time
from dataclasses import dataclass, field
from functools import lru_cache
import numpy as np
from rule_profiles.profile import RuleProfile
from .dealer import dealer_distribution

ACTIONS = ["STAND", "HIT", "DOUBLE", "SPLIT", "SURRENDER"]


class Cancelled(Exception):
    pass


class Timeout(Exception):
    pass


def best_total(hard: int, ace: bool) -> int:
    return hard + 10 if (ace and hard + 10 <= 21) else hard


def is_soft(hard: int, ace: bool) -> bool:
    return ace and hard + 10 <= 21


_BUST = np.array([-1.0, 0.0, 1.0, 0.0, 1.0])


@dataclass
class EVContext:
    rules: RuleProfile
    up: int                       # dealer upcard value 1..10
    cancel: object = None         # callable -> bool
    deadline: float | None = None  # perf_counter deadline
    truncated: bool = False
    nodes: int = 0
    _dealer_cache: dict = field(default_factory=dict)
    _memo: dict = field(default_factory=dict)

    def check(self):
        self.nodes += 1
        if self.nodes & 63 == 0:
            if self.cancel is not None and self.cancel():
                raise Cancelled()
            if self.deadline is not None and time.perf_counter() > self.deadline:
                raise Timeout()

    # -------------------------------------------------------- dealer / stand
    def dealer(self, counts: tuple):
        r = self._dealer_cache.get(counts)
        if r is None:
            r = dealer_distribution(np.array(counts), self.up,
                                    self.rules.dealer_hits_soft_17, self.rules.dealer_peek)
            self._dealer_cache[counts] = r
        return r

    def stand_vec(self, total: int, counts: tuple, stake: float = 1.0) -> np.ndarray:
        p, pbj = self.dealer(counts)
        bust = p[5]
        win = bust + sum(p[i] for i in range(5) if 17 + i < total)
        push = p[total - 17] if 17 <= total <= 21 else 0.0
        lose_nb = sum(p[i] for i in range(5) if 17 + i > total) if total >= 17 else (1.0 - bust if self.rules.dealer_peek else (1.0 - pbj - bust))
        if self.rules.dealer_peek:
            lose = lose_nb
            ev = stake * (win - lose)
        else:
            mult = 1.0 if self.rules.enhc_original_bet_only else stake
            lose = lose_nb + pbj
            ev = stake * (win - lose_nb) - pbj * mult
        return np.array([ev, win, lose, push, 0.0])

    # ------------------------------------------------------------ hit tree
    def play(self, hard: int, ace: bool, counts: tuple, depth: int) -> np.ndarray:
        """Best of stand / hit afterwards (no double, no split)."""
        if hard > 21:
            return _BUST
        key = (hard, ace, counts, depth)
        m = self._memo.get(key)
        if m is not None:
            return m
        self.check()
        t = best_total(hard, ace)
        stand = self.stand_vec(t, counts)
        res = stand
        if t < 21:
            if depth <= 0:
                self.truncated = True
            else:
                n = sum(counts)
                if n > 0:
                    hit = np.zeros(5)
                    for v in range(1, 11):
                        c = counts[v - 1]
                        if c:
                            nc = counts[:v - 1] + (c - 1,) + counts[v:]
                            hit += (c / n) * self.play(hard + v, ace or v == 1, nc, depth - 1)
                    if hit[0] > stand[0]:
                        res = hit
        self._memo[key] = res
        return res

    def hit_vec(self, hard, ace, counts, depth) -> np.ndarray:
        n = sum(counts)
        out = np.zeros(5)
        for v in range(1, 11):
            c = counts[v - 1]
            if c:
                nc = counts[:v - 1] + (c - 1,) + counts[v:]
                out += (c / n) * self.play(hard + v, ace or v == 1, nc, depth - 1)
        return out

    def double_allowed(self, hard: int, ace: bool) -> bool:
        if is_soft(hard, ace):
            return self.rules.double_restriction == "any"
        r = self.rules.double_restriction
        return (r == "any" and True) or (r == "9-11" and 9 <= hard <= 11) or (r == "10-11" and 10 <= hard <= 11)

    def double_vec(self, hard, ace, counts) -> np.ndarray:
        n = sum(counts)
        out = np.zeros(5)
        for v in range(1, 11):
            c = counts[v - 1]
            if c:
                nc = counts[:v - 1] + (c - 1,) + counts[v:]
                h = hard + v
                if h > 21:
                    vec = np.array([-2.0, 0.0, 1.0, 0.0, 1.0])
                else:
                    vec = self.stand_vec(best_total(h, ace or v == 1), nc, stake=2.0)
                out += (c / n) * vec
        return out

    # --------------------------------------------------------------- split
    def split_vec(self, v: int, counts: tuple, hands_left: int, depth: int) -> np.ndarray:
        """Two hands each starting with value v; `counts` already excludes both
        pair cards.  Returns [ev_total, per-hand win/lose/push/bust]."""
        key = ("S", v, counts, hands_left, depth)
        m = self._memo.get(key)
        if m is not None:
            return m
        n = sum(counts)
        acc = np.zeros(5)
        for d in range(1, 11):
            c = counts[d - 1]
            if not c:
                continue
            nc = counts[:d - 1] + (c - 1,) + counts[d:]
            acc += (c / n) * self._split_hand(v, d, nc, hands_left, depth)
        res = acc.copy()
        res[0] = 2.0 * acc[0]
        self._memo[key] = res
        return res

    def _split_hand(self, v: int, d: int, counts: tuple, hands_left: int, depth: int) -> np.ndarray:
        """Best play of one split hand (v, d); returns per-hand [ev, w, l, p, b]."""
        self.check()
        r = self.rules
        hard = v + d
        ace = v == 1 or d == 1
        t = best_total(hard, ace)
        if v == 1 and not r.hit_split_aces:
            cands = [self.stand_vec(t, counts)]
            if d == 1 and r.resplit_aces and hands_left > 0:
                cands.append(self.split_vec(1, counts, hands_left - 1, depth))
            return max(cands, key=lambda x: x[0])
        opts = [self.play(hard, ace, counts, depth)]
        if r.double_after_split and self.double_allowed(hard, ace):
            opts.append(self.double_vec(hard, ace, counts))
        if d == v and hands_left > 0:
            opts.append(self.split_vec(v, counts, hands_left - 1, depth))
        return max(opts, key=lambda x: x[0])


# ------------------------------------------------------------------ API
@dataclass
class ActionEV:
    action: str
    ev: float
    p_win: float
    p_lose: float
    p_push: float
    p_bust: float
    exact: bool

    def asdict(self):
        return self.__dict__.copy()


def hand_summary(cards_values: list[int]) -> tuple[int, bool]:
    hard = sum(cards_values)
    return hard, 1 in cards_values


def evaluate_actions(rules: RuleProfile, hand: list[int], up: int, counts10,
                     depth: int = 4, can_double: bool = True, can_split: bool = True,
                     can_surrender: bool = True, ctx: EVContext | None = None,
                     cancel=None, deadline: float | None = None) -> list[ActionEV]:
    """EV of every legal first-decision action for a 2+-card hand.

    `counts10`: remaining unseen cards by value 1..10 with ALL visible cards
    (this hand, other seats, dealer upcard) already removed.
    """
    ctx = ctx or EVContext(rules, up, cancel=cancel, deadline=deadline)
    counts = tuple(int(x) for x in counts10)
    hard, ace = hand_summary(hand)
    t = best_total(hard, ace)
    ctx.truncated = False
    out: list[ActionEV] = []

    def add(name, vec, exact=True):
        out.append(ActionEV(name, float(vec[0]), float(vec[1]), float(vec[2]),
                            float(vec[3]), float(vec[4]), exact))

    st = ctx.stand_vec(t, counts)
    add("STAND", st)
    if t < 21:
        ctx.truncated = False
        hv = ctx.hit_vec(hard, ace, counts, depth)
        add("HIT", hv, not ctx.truncated)
    first = len(hand) == 2
    if first and can_double and t < 21 and ctx.double_allowed(hard, ace):
        add("DOUBLE", ctx.double_vec(hard, ace, counts))
    if first and can_split and hand[0] == hand[1]:
        ctx.truncated = False
        sv = ctx.split_vec(hand[0], counts, rules.max_split_hands - 2, depth)
        add("SPLIT", sv, False)  # independence approximation => never flagged exact
    if first and can_surrender and rules.surrender == "late" and not rules.european_no_hole_card:
        add("SURRENDER", np.array([-0.5, 0, 1, 0, 0]))
    return out


def insurance_ev(counts10) -> float:
    """EV of the 0.5-unit insurance bet (pays 2:1)."""
    n = int(sum(counts10))
    if n <= 0:
        return 0.0
    p = counts10[9] / n
    return 0.5 * (3 * p - 1)


def blackjack_ev(rules: RuleProfile, up: int, counts10) -> dict:
    """Player holds a natural: value of the hand and even-money alternative."""
    n = int(sum(counts10))
    p_bj = 0.0
    if up == 1 and n:
        p_bj = counts10[9] / n
    elif up == 10 and n:
        p_bj = counts10[0] / n
    ev = rules.blackjack_payout * (1 - p_bj)
    return {"ev_stand": ev, "p_dealer_bj": p_bj,
            "ev_even_money": 1.0 if up == 1 and rules.even_money else None,
            "take_even_money": bool(up == 1 and rules.even_money and 1.0 > ev)}
