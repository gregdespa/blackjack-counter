"""Exact dealer outcome distribution, drawing WITHOUT replacement (Numba)."""
from __future__ import annotations
import numpy as np
from numba import njit

# outcome slots: 0..4 -> totals 17..21 ; 5 -> bust ; 6 -> natural blackjack


@njit(cache=True)
def _dealer(counts, up, hit_s17):
    """Iterative DFS with an explicit stack (recursive + cache=True segfaults in Numba)."""
    out = np.zeros(7)
    nleft = counts.sum()
    if nleft <= 0:
        return out
    MAXD = 32
    hard = np.zeros(MAXD, np.int64)
    ace = np.zeros(MAXD, np.bool_)
    ncards = np.zeros(MAXD, np.int64)
    prob = np.zeros(MAXD)
    nv = np.ones(MAXD, np.int64)
    drawn = np.zeros(MAXD, np.int64)
    sp = 0
    hard[0] = up
    ace[0] = up == 1
    ncards[0] = 1
    prob[0] = 1.0
    nv[0] = 1
    while sp >= 0:
        v = nv[sp]
        if v > 10:
            sp -= 1
            if sp >= 0:
                counts[drawn[sp] - 1] += 1
                nleft += 1
            continue
        nv[sp] = v + 1
        c = counts[v - 1]
        if c <= 0:
            continue
        p = prob[sp] * c / nleft
        h = hard[sp] + v
        a = ace[sp] or v == 1
        nc = ncards[sp] + 1
        if h > 21:
            out[5] += p
            continue
        best = h + 10 if (a and h + 10 <= 21) else h
        soft = a and h + 10 <= 21
        if nc == 2 and best == 21:
            out[6] += p
            continue
        if best > 17 or (best == 17 and not (soft and hit_s17)):
            out[best - 17] += p
            continue
        counts[v - 1] -= 1
        nleft -= 1
        drawn[sp] = v
        sp += 1
        hard[sp] = h
        ace[sp] = a
        ncards[sp] = nc
        prob[sp] = p
        nv[sp] = 1
    return out


def dealer_distribution(counts10, up: int, hit_s17: bool, peek: bool):
    """Return (p[6], p_bj) where p = [17,18,19,20,21,bust].

    counts10: remaining cards by value 1..10 AFTER removing every visible card
    (including the dealer upcard). With `peek` the 6 probabilities are
    conditioned on the dealer NOT having a natural (the player only acts then);
    without peek they are the unconditional non-natural outcomes (sum = 1-p_bj).
    """
    out = _dealer(np.asarray(counts10, dtype=np.int64).copy(), int(up), bool(hit_s17))
    p_bj = float(out[6])
    p = out[:6].copy()
    if peek and p_bj < 1.0:
        p = p / (1.0 - p_bj)
    return p, p_bj
