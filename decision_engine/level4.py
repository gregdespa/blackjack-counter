"""Level 4: uncertainty-aware policy comparison (asynchronous, cancellable)."""
from __future__ import annotations
import time
import numpy as np
from rule_profiles.profile import RuleProfile
from shoe_tracker.cards import RANK_VALUE
from uncertainty_engine.montecarlo import sample_compositions
from .ev import evaluate_actions, EVContext, Cancelled, Timeout


def counts10_of(mat: np.ndarray) -> np.ndarray:
    c = np.zeros(10, dtype=np.int64)
    np.add.at(c, RANK_VALUE - 1, mat.sum(axis=1))
    return c


def level4(rules: RuleProfile, hand: list[int], up: int, counts13x4: np.ndarray, n_unknown: int,
           n_samples: int = 60, depth: int = 3, budget_ms: float = 1500, cancel=None, seed: int = 0,
           can_double=True, can_split=True, can_surrender=True) -> dict:
    """EV of each action over plausible compositions (unobserved dealt cards removed at random).
    Returns mean/std per action and the probability that each action is the best one."""
    t0 = time.perf_counter(); deadline = t0 + budget_ms / 1000
    per: dict[str, list[float]] = {}; wins: dict[str, int] = {}; done = 0
    for comp in sample_compositions(counts13x4, n_unknown, n_samples, seed):
        if cancel and cancel(): raise Cancelled()
        if time.perf_counter() > deadline: break
        c10 = counts10_of(comp)
        try:
            ctx = EVContext(rules, up, cancel=cancel, deadline=deadline)
            res = evaluate_actions(rules, hand, up, c10, depth=depth, can_double=can_double,
                                   can_split=can_split, can_surrender=can_surrender, ctx=ctx)
        except Timeout:
            break
        for a in res: per.setdefault(a.action, []).append(a.ev)
        wins[max(res, key=lambda a: a.ev).action] = wins.get(max(res, key=lambda a: a.ev).action, 0) + 1
        done += 1
    out = {a: {"mean": float(np.mean(v)), "std": float(np.std(v, ddof=1)) if len(v) > 1 else 0.0,
               "p_best": wins.get(a, 0) / max(done, 1)} for a, v in per.items()}
    best = max(out, key=lambda k: out[k]["mean"]) if out else "INDETERMINATE"
    robust = out[best]["p_best"] if out else 0.0
    return {"actions": out, "best": best, "p_best": robust, "samples": done, "n_unknown": n_unknown,
            "elapsed_ms": (time.perf_counter() - t0) * 1000,
            "robust": bool(robust >= 0.9)}
