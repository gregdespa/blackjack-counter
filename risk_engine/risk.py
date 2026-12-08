"""Risk metrics and Kelly-type sizing (virtual money only)."""
from __future__ import annotations
import math
import numpy as np


def risk_of_ruin_gaussian(mu: float, var: float, bankroll: float) -> float:
    """Diffusion approximation  RoR = exp(-2 mu B / var)  (mu>0), 1 otherwise."""
    if mu <= 0: return 1.0
    return float(math.exp(-2.0 * mu * bankroll / var))


def max_drawdown(path: np.ndarray) -> float:
    peak = np.maximum.accumulate(path)
    return float((peak - path).max())


def simulate_paths(mu: float, sd: float, n_rounds: int, n_paths: int, bankroll: float,
                   loss_limit: float | None = None, seed: int = 0) -> dict:
    """Gaussian-increment Monte Carlo of bankroll paths: ruin / limit-hit prob and drawdown quantiles."""
    rng = np.random.default_rng(seed)
    inc = rng.normal(mu, sd, size=(n_paths, n_rounds))
    paths = bankroll + np.cumsum(inc, axis=1)
    ruin = (paths.min(axis=1) <= 0).mean()
    limit = (paths.min(axis=1) <= bankroll - loss_limit).mean() if loss_limit else None
    dd = np.array([max_drawdown(p) for p in paths[: min(n_paths, 2000)]])
    return {"p_ruin": float(ruin), "p_loss_limit": None if limit is None else float(limit),
            "drawdown_p50": float(np.median(dd)), "drawdown_p95": float(np.quantile(dd, .95)),
            "final_mean": float(paths[:, -1].mean())}


def kelly_fraction(mu: float, var: float) -> float:
    """Single-bet Kelly in units of bankroll: f* = mu / var (>= 0)."""
    return max(mu / var, 0.0) if var > 0 else 0.0
