"""Joint multi-seat analysis: seats share one dealer, so results are NOT independent.

`estimate_joint` simulates rounds drawn from the CURRENT unseen composition and
returns the mean vector and full covariance matrix of per-unit results for
[main(seat_1..k), perfect_pairs(seat_1..k), 21+3(seat_1..k)].
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from rule_profiles.profile import RuleProfile
from simulator.game import Game, Bets, BasicPolicy


@dataclass
class SeatState:
    """Per-seat state exposed to the UI/API (spec §12)."""
    seat_id: int
    deal_position: int
    user_controlled: bool = True
    cards: list[int] = field(default_factory=list)          # card ids of current hand
    split_hands: list[list[int]] = field(default_factory=list)
    main_bet: float = 0.0
    side_bets: dict[str, float] = field(default_factory=dict)
    state: str = "WAITING"          # WAITING | ACTIVE | STANDING | BUST | DONE
    result: float | None = None
    ev: dict[str, float] = field(default_factory=dict)
    reliability: str = "VALIDATED"

    def values(self):
        from shoe_tracker.cards import RANK_VALUE
        return [int(RANK_VALUE[c >> 2]) for c in self.cards]

    def hard_soft(self):
        v = self.values(); hard = sum(v); soft = 1 in v and hard + 10 <= 21
        return (hard + 10 if soft else hard), ("soft" if soft else "hard")


class _CompositionGame(Game):
    """A Game whose shoe is a random permutation of an explicit unseen composition."""
    def load_composition(self, counts: np.ndarray):
        ids = np.repeat(np.arange(52), counts.reshape(52).astype(int))
        self.rng.shuffle(ids)
        self._shoe = ids.tolist(); self._pos = 0
        self.total_cards = len(ids)
        self.rc = 0; self.seen10 = [0] * 10; self.seen_n = 0

    def need_shuffle(self): return False


def estimate_joint(rules: RuleProfile, counts: np.ndarray, n_seats: int, n_rounds: int = 20000,
                   seed: int = 0, policy=None) -> dict:
    policy = policy or BasicPolicy(rules)
    g = _CompositionGame(rules, seed=seed)
    k = n_seats
    samples = np.zeros((n_rounds, 3 * k))
    for r in range(n_rounds):
        g.load_composition(counts)
        g.decks = rules.decks   # (unused for counts10 in basic policy)
        out = g.play_round([Bets(1.0, 1.0, 1.0) for _ in range(k)], policy)
        for i in range(k):
            s = out["seats"].get(i)
            if s: samples[r, i], samples[r, k + i], samples[r, 2 * k + i] = s["main"], s["pp"], s["t3"]
    mu = samples.mean(axis=0); cov = np.cov(samples, rowvar=False)
    names = [f"main_{i}" for i in range(k)] + [f"pp_{i}" for i in range(k)] + [f"t3_{i}" for i in range(k)]
    se = np.sqrt(np.diag(cov) / n_rounds)
    return {"names": names, "mu": mu, "cov": cov, "se": se, "n": n_rounds,
            "corr": np.corrcoef(samples, rowvar=False)}
