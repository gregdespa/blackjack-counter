"""Tiered real-time decision engine (levels 1-4) with budgets and cancellation."""
from __future__ import annotations
import time
from dataclasses import dataclass, field, asdict
import numpy as np
from rule_profiles.profile import RuleProfile
from .basic import BasicStrategy
from . import deviations
from .ev import (evaluate_actions, EVContext, Cancelled, Timeout, insurance_ev,
                 blackjack_ev, ActionEV)

COLORS = {"HIT": "orange", "STAND": "green", "DOUBLE": "blue", "SPLIT": "purple",
          "SURRENDER": "red", "INDETERMINATE": "gray"}


@dataclass
class DecisionRequest:
    hand: list[int]                      # card values, A=1
    up: int                              # dealer upcard value
    counts10: list[int]                  # unseen cards by value 1..10 (ALL visible removed)
    shoe_id: str = ""
    round_id: int = 0
    state_version: int = 0
    hi_lo_tc: float | None = None
    first_decision: bool = True
    can_double: bool = True
    can_split: bool = True
    can_surrender: bool = True
    n_unknown: int = 0
    shoe_reliability: str = "VALIDATED"
    max_level: int = 3
    budget_ms: float = 40.0


@dataclass
class DecisionResult:
    action: str
    reference_action: str
    level: int
    evs: dict[str, float]
    gap: float
    p_win: float | None
    p_lose: float | None
    p_push: float | None
    p_bust: float | None
    reliability: str
    explanation: str
    assumptions: list[str]
    shoe_id: str
    round_id: int
    state_version: int
    elapsed_ms: float
    exact: bool = False
    deviation: str | None = None
    color: str = "gray"
    stale: bool = False

    def asdict(self):
        return asdict(self)


class DecisionEngine:
    def __init__(self, rules: RuleProfile):
        self.rules = rules
        self.basic = BasicStrategy(rules)

    # ---- level 1 ------------------------------------------------------
    def level1(self, req: DecisionRequest) -> str:
        return self.basic.action(req.hand, req.up, first_decision=req.first_decision,
                                 can_split=req.can_split, can_double=req.can_double)

    # ---- level 2 ------------------------------------------------------
    def level2(self, req: DecisionRequest):
        base = self.level1(req)
        act, name = deviations.apply_deviation(self.rules, req.hand, req.up, base, req.hi_lo_tc,
                                               req.first_decision, req.can_split, req.can_double)
        return act, name, base

    # ---- level 3 ------------------------------------------------------
    def level3(self, req: DecisionRequest, cancel=None, budget_ms: float | None = None):
        t0 = time.perf_counter()
        budget = (budget_ms if budget_ms is not None else req.budget_ms) / 1000.0
        ctx = EVContext(self.rules, req.up, cancel=cancel, deadline=t0 + budget)
        last, depth_used, exact = None, 0, False
        for depth in (1, 2, 3, 4, 6, 8, 12):
            try:
                res = evaluate_actions(self.rules, req.hand, req.up, req.counts10, depth=depth,
                                       can_double=req.can_double, can_split=req.can_split,
                                       can_surrender=req.can_surrender, ctx=ctx)
            except Timeout:
                break
            last, depth_used = res, depth
            if all(a.exact for a in res if a.action != "SPLIT"):
                exact = True
                break
            ctx.deadline = t0 + budget
        return last, depth_used, exact

    # ---- orchestrator ---------------------------------------------------
    def decide(self, req: DecisionRequest, cancel=None, current_version=None) -> DecisionResult:
        t0 = time.perf_counter()
        act2, dev, base = self.level2(req)
        level, action, evs, exact = 1, base, {}, False
        assumptions = [f"rules={self.rules.name}", "unseen cards = shoe minus all visible cards"]
        explanation = f"Basic strategy: {base}."
        if req.max_level >= 2 and dev:
            level, action = 2, act2
            explanation = f"Index play {dev} (Hi-Lo TC {req.hi_lo_tc:+.1f}): {act2} instead of {base}."
            assumptions.append("Hi-Lo indices valid for S17/DAS/peek/4-8D profile")
        elif req.max_level >= 2 and req.hi_lo_tc is not None:
            level = 2
            ok, why = deviations.applicable(self.rules)
            if not ok: assumptions.append(f"count deviations disabled: {why}")
        p = [None] * 4
        if req.max_level >= 3 and req.shoe_reliability not in ("INVALID",):
            try:
                res, depth, exact = self.level3(req, cancel)
            except Cancelled:
                res = None
            if res:
                evs = {a.action: round(a.ev, 5) for a in res}
                best = max(res, key=lambda a: a.ev)
                level = 3; action = best.action
                p = [best.p_win, best.p_lose, best.p_push, best.p_bust]
                srt = sorted((a.ev for a in res), reverse=True)
                gap = srt[0] - srt[1] if len(srt) > 1 else float("inf")
                explanation = (f"Composition-dependent EV: {action} "
                               f"({evs[action]:+.4f}); vs basic '{base}' "
                               f"({evs.get(base, float('nan')):+.4f}).")
                assumptions.append(f"depth={depth}{' (exact for hit/double/stand)' if exact else ' (truncated)'}")
                if "SPLIT" in evs:
                    assumptions.append("split EV uses sub-hand independence approximation")
        gap = float("inf")
        if evs:
            srt = sorted(evs.values(), reverse=True); gap = srt[0] - srt[1] if len(srt) > 1 else float("inf")
        rel = req.shoe_reliability
        if level == 3 and not exact: rel = _worse(rel, "ESTIMATED")
        if action == "SPLIT" and level == 3: rel = _worse(rel, "ESTIMATED")
        if req.shoe_reliability == "INVALID": action = "INDETERMINATE"
        stale = current_version is not None and current_version != req.state_version
        r = DecisionResult(
            action=action, reference_action=base, level=level, evs=evs,
            gap=gap if np.isfinite(gap) else 999.0, p_win=p[0], p_lose=p[1], p_push=p[2], p_bust=p[3],
            reliability=rel, explanation=explanation, assumptions=assumptions,
            shoe_id=req.shoe_id, round_id=req.round_id, state_version=req.state_version,
            elapsed_ms=(time.perf_counter() - t0) * 1000, exact=exact, deviation=dev,
            color=COLORS.get(action, "gray"), stale=stale)
        return r

    # ---- insurance / even money ---------------------------------------
    def insurance(self, counts10, hi_lo_tc=None, player_blackjack=False) -> dict:
        ev = insurance_ev(counts10)
        n = sum(counts10)
        out = {"ev_insurance": ev, "p_ten": counts10[9] / n if n else 0.0,
               "take": ev > 0, "hi_lo_index_take": deviations.take_insurance(hi_lo_tc)}
        if player_blackjack:
            out["even_money"] = blackjack_ev(self.rules, 1, counts10)
        return out


_ORD = ["VALIDATED", "ESTIMATED", "DEGRADED", "INDETERMINATE", "INVALID"]
def _worse(a, b): return a if _ORD.index(a) >= _ORD.index(b) else b
