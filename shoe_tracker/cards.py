"""Card encoding shared by every module.

rank index 0..12  -> A,2,3,4,5,6,7,8,9,10,J,Q,K
suit index 0..3   -> S(pique),H(coeur),C(trefle),D(carreau)
card id = rank*4 + suit  (0..51)
value index 1..10 (A=1, figures=10); counts10[v-1] aggregates ranks by value.
"""
from __future__ import annotations
import numpy as np

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["S", "H", "C", "D"]
SUIT_SYMBOLS = ["♠", "♥", "♣", "♦"]
SUIT_COLOR = [0, 1, 0, 1]  # 0 black, 1 red
RANK_VALUE = np.array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 10, 10, 10], dtype=np.int64)


def card_id(rank: int, suit: int) -> int:
    return rank * 4 + suit


def rank_of(cid: int) -> int:
    return cid >> 2


def suit_of(cid: int) -> int:
    return cid & 3


def value_of(rank: int) -> int:
    return int(RANK_VALUE[rank])


def parse_card(s: str) -> int:
    """'AS','10H','kd' -> card id."""
    s = s.strip().upper()
    r, su = s[:-1], s[-1]
    if r not in RANKS or su not in SUITS:
        raise ValueError(f"invalid card {s!r}")
    return card_id(RANKS.index(r), SUITS.index(su))


def card_str(cid: int) -> str:
    return RANKS[rank_of(cid)] + SUITS[suit_of(cid)]
