"""Exact combinatorial side-bet engines (draw without replacement).

All engines take a (13,4) integer count matrix = cards still in the shoe
(or unseen), so every seen card has already been removed.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from shoe_tracker.cards import SUIT_COLOR

# ---------------------------------------------------------------- helpers
@dataclass
class SideBetResult:
    bet_id: str
    probabilities: dict[str, float]
    pays: dict[str, float]
    p_win: float
    ev: float                 # net EV per unit staked
    variance: float
    house_edge: float         # -ev (positive favours the casino)
    cards_used: str
    exact: bool = True
    std_error: float | None = None   # Monte-Carlo only

    def to_dict(self) -> dict:
        return {k: (v if not isinstance(v, np.floating) else float(v))
                for k, v in self.__dict__.items()}


def _summarise(bet_id, probs, pays, cards_used, exact=True, se=None) -> SideBetResult:
    p_win = float(sum(probs.values()))
    ev = sum(probs[k] * pays[k] for k in probs) - (1.0 - p_win)
    ex2 = sum(probs[k] * pays[k] ** 2 for k in probs) + (1.0 - p_win)
    return SideBetResult(bet_id, {k: float(v) for k, v in probs.items()}, dict(pays),
                         p_win, float(ev), float(ex2 - ev * ev), float(-ev), cards_used,
                         exact, se)


# ----------------------------------------------------------- perfect pairs
PP_PAYS = {"mixed": 6.0, "coloured": 12.0, "perfect": 25.0}


def perfect_pairs_probs(counts: np.ndarray) -> dict[str, float]:
    c = counts.astype(np.float64)
    n = c.sum()
    if n < 2:
        return {"mixed": 0.0, "coloured": 0.0, "perfect": 0.0}
    denom = n * (n - 1)
    perfect = float((c * (c - 1)).sum() / denom)
    color = np.array(SUIT_COLOR)
    coloured = mixed = 0.0
    for s1 in range(4):
        for s2 in range(4):
            if s1 == s2:
                continue
            tot = float((c[:, s1] * c[:, s2]).sum())
            if color[s1] == color[s2]:
                coloured += tot
            else:
                mixed += tot
    return {"mixed": mixed / denom, "coloured": coloured / denom, "perfect": perfect}


def perfect_pairs(counts: np.ndarray, pays: dict[str, float] | None = None) -> SideBetResult:
    pays = pays or PP_PAYS
    return _summarise("perfect_pairs", perfect_pairs_probs(counts), pays,
                      "player first two cards")


# ------------------------------------------------------------------ 21+3
T3_PAYS = {"flush": 5.0, "straight": 10.0, "three_of_a_kind": 30.0,
           "straight_flush": 40.0, "suited_trips": 100.0}
_T3_CATS = ["none", "flush", "straight", "three_of_a_kind", "straight_flush", "suited_trips"]


def _build_category_tensor() -> np.ndarray:
    """cat[a,b,c] over card ids 0..51 (rank*4+suit) as small ints (index in _T3_CATS).

    Priority: suited trips > straight flush > three of a kind > straight > flush.
    Straights: three consecutive ranks; the Ace is high OR low (A-2-3, Q-K-A)
    but there is no wrap-around (K-A-2 is NOT a straight).
    """
    ids = np.arange(52)
    r = ids >> 2
    s = ids & 3
    ra, rb, rc = r[:, None, None], r[None, :, None], r[None, None, :]
    sa, sb, sc = s[:, None, None], s[None, :, None], s[None, None, :]
    same_suit = (sa == sb) & (sb == sc)
    trips = (ra == rb) & (rb == rc)
    # straight: ranks mapped A=1..K=13; low-ace set {1,2,3}; high-ace set {12,13,1->14}
    lo = np.stack(np.broadcast_arrays(ra, rb, rc), -1) + 1           # A=1
    hi = np.where(lo == 1, 14, lo)
    def is_seq(x):
        mx, mn = x.max(-1), x.min(-1)
        distinct = (x[..., 0] != x[..., 1]) & (x[..., 1] != x[..., 2]) & (x[..., 0] != x[..., 2])
        return distinct & (mx - mn == 2)
    straight = is_seq(lo) | is_seq(hi)
    cat = np.zeros((52, 52, 52), dtype=np.int8)
    cat[same_suit] = 1                       # flush
    cat[straight] = 2
    cat[trips] = 3
    cat[straight & same_suit] = 4
    cat[trips & same_suit] = 5
    return cat


_CAT = _build_category_tensor()


def twentyone_plus_three_probs(counts: np.ndarray) -> dict[str, float]:
    n = counts.astype(np.float64).reshape(52)  # index = rank*4+suit, matches card id
    N = n.sum()
    if N < 3:
        return {k: 0.0 for k in T3_PAYS}
    # ordered triples of distinct physical cards
    wa = n[:, None, None]
    wb = n[None, :, None] - np.eye(52)[:, :, None]            # minus 1 if b==a
    eye = np.eye(52)
    wc = (n[None, None, :] - eye[:, None, :] - eye[None, :, :])
    w = wa * np.clip(wb, 0, None) * np.clip(wc, 0, None) / (N * (N - 1) * (N - 2))
    out = {}
    for i, k in enumerate(_T3_CATS):
        if i == 0:
            continue
        out[k] = float(w[_CAT == i].sum())
    return out


def twentyone_plus_three(counts: np.ndarray, pays: dict[str, float] | None = None) -> SideBetResult:
    pays = pays or T3_PAYS
    return _summarise("21+3", twentyone_plus_three_probs(counts), pays,
                      "player first two cards + dealer upcard")


def classify_21p3(c1: int, c2: int, c3: int) -> str:
    return _T3_CATS[int(_CAT[c1, c2, c3])]


# ------------------------------------------------------------- monte carlo
def monte_carlo(bet: str, counts: np.ndarray, n: int, seed: int = 0,
                pays: dict[str, float] | None = None) -> SideBetResult:
    """Independent estimator that never touches the combinatorial code paths
    (shuffles an explicit card list, classifies every hand with plain logic)."""
    rng = np.random.default_rng(seed)
    deck = np.repeat(np.arange(52), counts.reshape(52).astype(int))
    k = 2 if bet == "perfect_pairs" else 3
    pays = pays or (PP_PAYS if bet == "perfect_pairs" else T3_PAYS)
    tally = {key: 0 for key in pays}
    # fast partial shuffles: draw k distinct positions per trial
    idx = np.argsort(rng.random((n, len(deck))), axis=1)[:, :k] if len(deck) * n < 5e7 else None
    if idx is None:
        idx = np.stack([rng.choice(len(deck), size=k, replace=False) for _ in range(n)])
    draws = deck[idx]
    for row in draws:
        if bet == "perfect_pairs":
            a, b = int(row[0]), int(row[1])
            if a >> 2 == b >> 2:
                if a == b: tally["perfect"] += 1
                elif SUIT_COLOR[a & 3] == SUIT_COLOR[b & 3]: tally["coloured"] += 1
                else: tally["mixed"] += 1
        else:
            cat = _plain_classify([int(x) for x in row])
            if cat != "none":
                tally[cat] += 1
    probs = {key: v / n for key, v in tally.items()}
    res = _summarise(bet, probs, pays, "monte-carlo", exact=False)
    ex2 = sum(probs[k_] * pays[k_] ** 2 for k_ in probs) + (1 - res.p_win)
    res.std_error = float(np.sqrt(max(ex2 - res.ev ** 2, 0) / n))
    return res


def _plain_classify(cards: list[int]) -> str:
    ranks = sorted(c >> 2 for c in cards)
    suited = len({c & 3 for c in cards}) == 1
    trips = len(set(ranks)) == 1
    def seq(rs):
        return len(set(rs)) == 3 and rs[2] - rs[0] == 2
    low = sorted(r + 1 for r in ranks)
    high = sorted(14 if r == 0 else r + 1 for r in ranks)
    straight = seq(low) or seq(high)
    if trips and suited: return "suited_trips"
    if straight and suited: return "straight_flush"
    if trips: return "three_of_a_kind"
    if straight: return "straight"
    if suited: return "flush"
    return "none"
