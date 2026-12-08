"""Counting systems. Tags indexed by rank A,2..10,J,Q,K (13 entries).

Conventions (documented in docs/MATH.md):
  * Running count (RC) = sum of tags of every card observed in the current shoe.
  * KO is unbalanced: initial running count IRC = -4*(decks-1).
  * True count (TC) = RC / decks_remaining, where decks_remaining is the
    estimated remaining cards / 52, rounded to the nearest 0.5 deck when
    `round_half_deck=True` (default for the 'practical' TC); the exact value is
    always reported too.  Wong Halves uses fractional tags.
  * TC is only meaningful for balanced systems (KO has none; we report the
    'key count' distance instead).
"""
from __future__ import annotations
import numpy as np

def _t(a): return np.array(a, dtype=np.float64)

#           A   2   3   4   5   6   7   8   9  10   J   Q   K
TAGS = {
 "hi_lo":      _t([-1, 1, 1, 1, 1, 1, 0, 0, 0,-1,-1,-1,-1]),
 "ko":         _t([-1, 1, 1, 1, 1, 1, 1, 0, 0,-1,-1,-1,-1]),
 "hi_opt_1":   _t([ 0, 0, 1, 1, 1, 1, 0, 0, 0,-1,-1,-1,-1]),
 "hi_opt_2":   _t([ 0, 1, 1, 2, 2, 1, 1, 0, 0,-2,-2,-2,-2]),
 "omega_2":    _t([ 0, 1, 1, 2, 2, 2, 1, 0,-1,-2,-2,-2,-2]),
 "wong_halves":_t([-1, .5, 1, 1, 1.5, 1, .5, 0,-.5,-1,-1,-1,-1]),
 "zen":        _t([-1, 1, 1, 2, 2, 2, 1, 0, 0,-2,-2,-2,-2]),
}
BALANCED = {k: k != "ko" for k in TAGS}


def initial_running_count(system: str, decks: int) -> float:
    return -4.0 * (decks - 1) if system == "ko" else 0.0


def rank_seen(counts: np.ndarray, decks: int) -> np.ndarray:
    """Cards seen per rank from the (13,4) remaining matrix."""
    return decks * 4 - counts.sum(axis=1)


def running_count(system: str, counts: np.ndarray, decks: int) -> float:
    return initial_running_count(system, decks) + float(TAGS[system] @ rank_seen(counts, decks))


def decks_remaining(remaining: int, round_half_deck: bool = False) -> float:
    d = remaining / 52.0
    return max(round(d * 2) / 2, 0.5) if round_half_deck else max(d, 1e-9)


def true_count(system: str, counts: np.ndarray, decks: int, round_half_deck: bool = True) -> float | None:
    if not BALANCED[system]:
        return None
    rem = int(counts.sum())
    return running_count(system, counts, decks) / decks_remaining(rem, round_half_deck)


def ace_side_count(counts: np.ndarray, decks: int) -> dict:
    """Aces remaining vs expectation for the remaining decks (excess per deck)."""
    rem = int(counts.sum()); aces = int(counts[0].sum())
    expected = 4.0 * rem / 52.0
    return {"aces_remaining": aces, "expected": expected, "excess": aces - expected}


def suit_count(counts: np.ndarray) -> dict:
    s = counts.sum(axis=0); rem = max(int(s.sum()), 1)
    exp = rem / 4.0
    return {"remaining": s.tolist(), "imbalance": (s - exp).tolist(),
            "max_suit_share": float(s.max() / rem)}


def count_std(system: str, counts: np.ndarray, n_unknown: int) -> float:
    """Std-dev of the RC error caused by `n_unknown` unobserved dealt cards,
    modelled as a draw (without replacement) from the remaining distribution."""
    rc = counts.sum(axis=1).astype(float); n = rc.sum()
    if n <= 1 or n_unknown <= 0:
        return 0.0
    p = rc / n; tag = TAGS[system]
    var = float((p * tag * tag).sum() - (p * tag).sum() ** 2)
    fpc = (n - n_unknown) / max(n - 1, 1)             # finite-population correction
    return float(np.sqrt(max(var * n_unknown * fpc, 0.0)))


def all_systems(counts: np.ndarray, decks: int, n_unknown: int = 0) -> dict:
    out = {}
    for k in TAGS:
        out[k] = {"running": running_count(k, counts, decks),
                  "true": true_count(k, counts, decks, True),
                  "true_exact": true_count(k, counts, decks, False),
                  "rc_std": count_std(k, counts, n_unknown)}
    out["ace_side_count"] = ace_side_count(counts, decks)
    out["suit_count"] = suit_count(counts)
    return out
