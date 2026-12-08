"""Shoe composition: a 13x4 matrix of remaining card counts."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from .cards import RANK_VALUE, RANKS


class ImpossibleComposition(ValueError):
    """Raised when a removal would make a count negative."""


@dataclass
class Composition:
    decks: int
    counts: np.ndarray  # (13,4) int16 remaining

    @classmethod
    def fresh(cls, decks: int = 8) -> "Composition":
        return cls(decks, np.full((13, 4), decks, dtype=np.int16))

    def copy(self) -> "Composition":
        return Composition(self.decks, self.counts.copy())

    # ---- mutation -------------------------------------------------------
    def remove(self, rank: int, suit: int) -> None:
        if self.counts[rank, suit] <= 0:
            raise ImpossibleComposition(
                f"no {RANKS[rank]} of suit {suit} left (would go negative)")
        self.counts[rank, suit] -= 1

    def add(self, rank: int, suit: int) -> None:
        if self.counts[rank, suit] >= self.decks:
            raise ImpossibleComposition("more than `decks` copies of one card")
        self.counts[rank, suit] += 1

    # ---- derived statistics --------------------------------------------
    @property
    def total_cards(self) -> int:
        return self.decks * 52

    @property
    def remaining(self) -> int:
        return int(self.counts.sum())

    @property
    def seen(self) -> int:
        return self.total_cards - self.remaining

    @property
    def decks_remaining(self) -> float:
        return self.remaining / 52.0

    @property
    def penetration(self) -> float:
        return self.seen / self.total_cards

    def rank_counts(self) -> np.ndarray:
        return self.counts.sum(axis=1).astype(np.int64)

    def suit_counts(self) -> np.ndarray:
        return self.counts.sum(axis=0).astype(np.int64)

    def value_counts10(self) -> np.ndarray:
        """Remaining cards aggregated by blackjack value 1..10 (index v-1)."""
        rc = self.rank_counts()
        out = np.zeros(10, dtype=np.int64)
        np.add.at(out, RANK_VALUE - 1, rc)
        return out

    def stats(self) -> dict:
        rc = self.rank_counts()
        n = max(self.remaining, 1)
        low = int(rc[1:6].sum())          # 2..6
        high = int(rc[9:13].sum() + rc[0])  # 10,J,Q,K,A
        return {
            "remaining": self.remaining, "seen": self.seen,
            "decks_remaining": self.decks_remaining,
            "penetration": self.penetration,
            "rank_counts": rc.tolist(), "suit_counts": self.suit_counts().tolist(),
            "aces": int(rc[0]), "faces": int(rc[10:13].sum()),
            "tens": int(rc[9:13].sum()),
            "low_fraction": low / n, "high_fraction": high / n,
        }

    def validate(self) -> list[str]:
        """Return list of violations; empty if the composition is possible."""
        errs = []
        if (self.counts < 0).any():
            errs.append("negative count")
        if (self.counts > self.decks).any():
            errs.append(f"more than {self.decks} copies of a rank/suit")
        return errs
