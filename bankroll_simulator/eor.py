"""Effects of removal (EOR) derived from the exact composition-dependent solver.

EV(round | composition) ~= EV0 + sum_v EOR_v * removed_v   (first-order, per card of value v removed)
EOR is computed by finite differences on `round_ev` and cached per rule profile.
"""
from __future__ import annotations
import json, hashlib, pathlib
import numpy as np
from concurrent.futures import ProcessPoolExecutor
from rule_profiles.profile import RuleProfile
from decision_engine.house_edge import round_ev

DIR = pathlib.Path(__file__).resolve().parent.parent / "models"


def _job(args):
    rules_json, v, delta, depth = args
    rules = RuleProfile.model_validate_json(rules_json)
    c = np.full(10, 4 * rules.decks, dtype=np.int64); c[9] = 16 * rules.decks
    c[v - 1] -= delta
    return round_ev(rules, c, depth=depth)


def compute_eor(rules: RuleProfile, depth: int = 3, frac: float = 0.25, workers: int = 4) -> dict:
    base = np.full(10, 4 * rules.decks, dtype=np.int64); base[9] = 16 * rules.decks
    deltas = [max(1, int(base[v] * frac)) for v in range(10)]
    jobs = [(rules.model_dump_json(), 0, 0, depth)] + [(rules.model_dump_json(), v + 1, deltas[v], depth) for v in range(10)]
    with ProcessPoolExecutor(workers) as ex:
        evs = list(ex.map(_job, jobs))
    ev0 = evs[0]
    eor = [(evs[v + 1] - ev0) / deltas[v] for v in range(10)]
    return {"ev0": ev0, "eor": eor, "depth": depth, "frac": frac}


def load_eor(rules: RuleProfile, rebuild: bool = False) -> dict:
    h = hashlib.sha1(rules.key().encode()).hexdigest()[:10]
    p = DIR / f"eor-{h}.json"
    if p.exists() and not rebuild: return json.loads(p.read_text())
    d = compute_eor(rules); p.write_text(json.dumps(d)); return d


def edge_from_counts10(model: dict, counts10, rules: RuleProfile) -> float:
    """First-order model in PROPORTIONS:  EV ~ EV0 + sum_u G_u (p_u - p0_u),  G_u = -EOR_u * (N0 - delta_u).
    (EV depends on proportions only: removing cards proportionally leaves it unchanged, which a model linear in
    removed COUNTS cannot express.)"""
    base = np.full(10, 4 * rules.decks, dtype=float); base[9] = 16 * rules.decks
    n0 = base.sum(); c = np.asarray(counts10, dtype=float); n = c.sum()
    if n <= 0: return float(model["ev0"])
    delta = np.maximum(1, (base * model["frac"]).astype(int))
    G = -np.asarray(model["eor"]) * (n0 - delta)
    return float(model["ev0"] + G @ (c / n - base / n0))
