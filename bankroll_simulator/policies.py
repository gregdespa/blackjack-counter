"""Virtual-money stake policies (simulation only).

Hard rules enforced by tests:
  * no policy ever increases a stake because of earlier LOSSES (no martingale / recovery logic): stakes are a
    non-decreasing function of the current bankroll and depend on nothing else from the P&L history;
  * sitting out (stake 0) is always allowed;
  * the exposure cap / risk budget are hard limits.
"""
from __future__ import annotations
import numpy as np
from simulator.game import Bets


class _Base:
    def stake_for(self, game, bankroll: float, n_seats: int) -> float: raise NotImplementedError

    def bets(self, game, n_seats: int, bankroll: float = 1e9) -> list[Bets]:
        s = float(self.stake_for(game, bankroll, n_seats))
        return [Bets(s) for _ in range(n_seats)]


class FlatBet(_Base):
    def __init__(self, rules, unit=1.0, **_): self.unit = unit
    def stake_for(self, game, bankroll, n_seats): return self.unit if bankroll >= self.unit else 0.0


class HiLoRamp(_Base):
    """Hi-Lo spread: unit * clamp(1 + slope*(tc-1), 1, max_spread); optional back-counting (sit out below `wong_below`)."""
    def __init__(self, rules, unit=1.0, max_spread=8, slope=1.0, wong_below=None, **_):
        self.unit, self.max_spread, self.slope, self.wong = unit, max_spread, slope, wong_below
    def stake_for(self, game, bankroll, n_seats):
        tc = game.hi_lo_tc()
        if self.wong is not None and tc < self.wong: return 0.0
        return min(self.unit * min(max(1 + self.slope * (tc - 1), 1.0), self.max_spread), bankroll)


class CompositionKelly(_Base):
    """Stake from the composition-dependent edge (effects of removal derived from the exact solver).

    stake = kappa * bankroll * (edge - z*se) / (sigma2 * (1 + (k-1)*rho)),  clipped to [min,max] and to the
    exposure cap; kappa=1 is full Kelly, kappa<1 fractional Kelly; z>0 shrinks the edge by its uncertainty."""
    def __init__(self, rules, kappa=0.5, unit=1.0, max_bet=100.0, sit_out=True, z=0.0, model_se=0.0,
                 exposure_cap=None, sigma2=1.33, rho=0.35, **_):
        from .eor import load_eor
        self.rules, self.model = rules, load_eor(rules)
        self.kappa, self.unit, self.max_bet, self.sit_out, self.z, self.se = kappa, unit, max_bet, sit_out, z, model_se
        self.cap, self.sigma2, self.rho = exposure_cap, sigma2, rho

    def stake_for(self, game, bankroll, n_seats):
        from .eor import edge_from_counts10
        edge = edge_from_counts10(self.model, game.unseen10(), self.rules) - self.z * self.se
        if edge <= 0: return 0.0 if self.sit_out else min(self.unit, bankroll)
        keff = 1 + (n_seats - 1) * self.rho
        s = self.kappa * bankroll * edge / (self.sigma2 * keff)
        hi = self.max_bet if self.cap is None else min(self.max_bet, self.cap * bankroll / n_seats)
        s = min(s, hi, bankroll / (2 * n_seats))            # keep room for a double on every seat
        return max(s, self.unit) if bankroll >= self.unit * 2 * n_seats else 0.0


def make_bet_policy(name, rules, **kw):
    presets = {
        "flat": (FlatBet, {}),
        "hilo_ramp": (HiLoRamp, {}),
        "hilo_wong": (HiLoRamp, {"wong_below": 0.0}),
        "composition_kelly": (CompositionKelly, {"kappa": 1.0}),
        "composition_half_kelly": (CompositionKelly, {"kappa": 0.5}),
        "composition_constrained": (CompositionKelly, {"kappa": 0.5, "exposure_cap": 0.02}),
        "composition_uncertainty": (CompositionKelly, {"kappa": 0.5, "z": 1.5, "model_se": 0.0022}),
    }
    if name not in presets: raise ValueError(f"unknown bet policy {name}")
    cls, base = presets[name]
    return cls(rules, **{**base, **kw})
