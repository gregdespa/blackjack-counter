"""Quantify the effect of unobserved dealt cards by sampling plausible compositions."""
from __future__ import annotations
import numpy as np


def sample_compositions(counts: np.ndarray, n_unknown: int, n_samples: int, seed: int = 0):
    """Yield (13,4) matrices obtained by removing `n_unknown` random cards from `counts`
    (multivariate hypergeometric: the unseen-but-dealt cards are a random subset)."""
    rng = np.random.default_rng(seed)
    flat = counts.reshape(52).astype(np.int64)
    for _ in range(n_samples):
        if n_unknown <= 0:
            yield counts.copy(); continue
        removed = rng.multivariate_hypergeometric(flat, min(n_unknown, int(flat.sum())))
        yield (flat - removed).reshape(13, 4)


def propagate(fn, counts: np.ndarray, n_unknown: int, n_samples: int = 200, seed: int = 0) -> dict:
    """Apply `fn(counts)->float` over plausible compositions; return mean/std/quantiles."""
    vals = np.array([fn(c) for c in sample_compositions(counts, n_unknown, n_samples, seed)])
    return {"mean": float(vals.mean()), "std": float(vals.std(ddof=1)) if len(vals) > 1 else 0.0,
            "p05": float(np.quantile(vals, .05)), "p95": float(np.quantile(vals, .95)),
            "n_samples": len(vals), "n_unknown": n_unknown}
