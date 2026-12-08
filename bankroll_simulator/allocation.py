"""Joint allocation of virtual stakes across seats and side bets.

maximise   mu^T x  -  (lambda/2) x^T Sigma x
subject to 0 <= x_i <= max_i, sum(x) + reserve(x) <= exposure_cap, x_i in {0} U [min_i, max_i]
where lambda = 1/(kappa*B): kappa=1 is full (growth-optimal approximation) Kelly,
kappa<1 fractional Kelly.  Sitting out (x = 0) is always allowed.  Nothing here
looks at past losses (no martingale / recovery logic).
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from scipy.optimize import minimize


@dataclass
class AllocationInput:
    mu: np.ndarray                  # EV per unit staked, per asset
    cov: np.ndarray                 # covariance of per-unit results
    names: list[str]
    bankroll: float
    min_bet: float = 1.0
    max_bet: float = 100.0
    kappa: float = 0.5              # Kelly fraction
    exposure_cap: float | None = None      # max total stake per round
    reserve_double: float = 0.0     # extra capital reserved per unit of main stake (doubles)
    reserve_split: float = 0.0      # extra capital reserved per unit of main stake (splits)
    main_idx: list[int] = field(default_factory=list)   # indices of main-hand assets
    risk_budget: float | None = None  # max std-dev of the round result
    mu_se: np.ndarray | None = None   # standard error of mu (uncertainty-aware)
    z: float = 1.0                  # shrink mu by z*se when se is given
    loss_limit: float | None = None


def _solve(inp: AllocationInput, mu: np.ndarray, active: np.ndarray) -> np.ndarray:
    n = len(mu); lam = 1.0 / (max(inp.kappa, 1e-6) * inp.bankroll)
    S = inp.cov
    idx = np.where(active)[0]
    if len(idx) == 0: return np.zeros(n)
    m, C = mu[idx], S[np.ix_(idx, idx)]
    main = np.array([i in inp.main_idx for i in idx], dtype=float)
    res_coef = (inp.reserve_double + inp.reserve_split) * main
    cap = inp.exposure_cap if inp.exposure_cap is not None else inp.bankroll * 0.2

    def f(x): return -(m @ x - 0.5 * lam * x @ C @ x)
    def g(x): return -(m - lam * C @ x)
    cons = [{"type": "ineq", "fun": lambda x: cap - x.sum() - res_coef @ x}]
    if inp.risk_budget:
        cons.append({"type": "ineq", "fun": lambda x: inp.risk_budget ** 2 - x @ C @ x})
    if inp.loss_limit:   # 3-sigma single-round loss must fit in the limit
        cons.append({"type": "ineq", "fun": lambda x: inp.loss_limit - 3.0 * np.sqrt(max(x @ C @ x, 0)) + m @ x})
    bounds = [(0.0, inp.max_bet)] * len(idx)
    x0 = np.full(len(idx), min(inp.min_bet, inp.max_bet))
    r = minimize(f, x0, jac=g, bounds=bounds, constraints=cons, method="SLSQP",
                 options={"maxiter": 200, "ftol": 1e-12})
    x = np.clip(r.x, 0, inp.max_bet)
    out = np.zeros(n); out[idx] = x
    return out


def allocate(inp: AllocationInput) -> dict:
    mu = inp.mu.copy()
    if inp.mu_se is not None:
        mu = mu - inp.z * inp.mu_se
    active = mu > 0                       # never stake on a non-positive (shrunk) edge
    x = _solve(inp, mu, active)
    for _ in range(4):                    # enforce {0} U [min, max]: drop tiny stakes and re-solve
        small = (x > 0) & (x < inp.min_bet)
        if not small.any(): break
        # raise to min only if it is still worth it, else drop to zero
        for i in np.where(small)[0]:
            xi = np.zeros_like(x); xi[i] = inp.min_bet
            gain = mu[i] * inp.min_bet - 0.5 / (inp.kappa * inp.bankroll) * inp.min_bet ** 2 * inp.cov[i, i]
            if gain <= 0: active[i] = False
            else: x[i] = inp.min_bet
        x = _solve(inp, mu, active & (x > 0)) if (x < inp.min_bet).any() and (x > 0).any() else x
        x = np.where((x > 0) & (x < inp.min_bet), 0.0, x)
    x = np.where(x < 1e-9, 0.0, x)
    var = float(x @ inp.cov @ x); ev = float(inp.mu @ x)
    main = np.array([i in inp.main_idx for i in range(len(x))], dtype=float)
    reserve = float((inp.reserve_double + inp.reserve_split) * (main @ x))
    return {"stakes": dict(zip(inp.names, map(float, x))), "total_stake": float(x.sum()),
            "reserve_doubles_splits": reserve, "exposure": float(x.sum() + reserve),
            "ev": ev, "std": float(np.sqrt(var)), "sit_out": bool((x == 0).all())}
