"""Parallel, seed-reproducible Monte-Carlo backtesting (sessions with a virtual bankroll)."""
from __future__ import annotations
import time, math
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from rule_profiles.profile import RuleProfile
from simulator.game import Game, Bets, BasicPolicy, HiLoPolicy, CompositionPolicy


_OBSERVER = None


def _make_policy(name, rules):
    if name == "basic": return BasicPolicy(rules)
    if name == "hilo": return HiLoPolicy(rules)
    if name == "composition": return CompositionPolicy(rules, depth=2)
    raise ValueError(name)


def _session(args):
    (rules_json, policy, seed, rounds, n_seats, bet_fn, bet_params, bankroll0, loss_limit, rank_error, miss_rate, pen) = args
    from bankroll_simulator.policies import make_bet_policy
    rules = RuleProfile.model_validate_json(rules_json)
    g = Game(rules, seed=seed, rank_error=rank_error, miss_rate=miss_rate)
    if pen is not None: rules.penetration = pen
    pol = _make_policy(policy, rules)
    global _OBSERVER
    _OBSERVER = BasicPolicy(rules)
    bet = make_bet_policy(bet_fn, rules, **(bet_params or {}))
    B = bankroll0; peak = B; mdd = 0.0
    staked = 0.0; hands = 0; played = 0; sat_out = 0; ruined = False; hit_limit = False
    shoe_ev: dict[int, float] = {}; net_rounds = np.zeros(rounds)
    for r in range(rounds):
        bets = bet.bets(g, n_seats, B)
        if sum(b.main for b in bets) <= 0:
            sat_out += 1
            g.observe_round(_OBSERVER)       # back-counting: the table keeps dealing to other players while we sit out
            continue
        out = g.play_round(bets, pol)
        s = sum(v["main"] + v["pp"] + v["t3"] + v["ins"] for v in out["seats"].values())
        B += s; net_rounds[r] = s
        staked += sum(b.main for b in bets); hands += out["n_hands"]; played += 1
        shoe_ev[g.shoes_played] = shoe_ev.get(g.shoes_played, 0.0) + s
        peak = max(peak, B); mdd = max(mdd, peak - B)
        if B < 1.0: ruined = True; break
        if loss_limit and B <= bankroll0 - loss_limit: hit_limit = True; break
    return {"final": B, "net": B - bankroll0, "staked": staked, "hands": hands, "played": played, "sat_out": sat_out,
            "mdd": mdd, "ruined": ruined, "limit": hit_limit, "shoes": np.array(list(shoe_ev.values())), "rounds": rounds,
            "var_round": float(net_rounds[net_rounds != 0].var()) if played > 1 else 0.0}


def run_sessions(rules: RuleProfile, policy="basic", bet_fn="flat", bet_params=None, n_sessions=200, rounds=5000,
                 n_seats=1, bankroll0=1000.0, loss_limit=None, seed=0, rank_error=0.0, miss_rate=0.0,
                 penetration=None, workers=4) -> dict:
    t0 = time.perf_counter()
    jobs = [(rules.model_dump_json(), policy, seed * 1_000_003 + k, rounds, n_seats, bet_fn, bet_params, bankroll0,
             loss_limit, rank_error, miss_rate, penetration) for k in range(n_sessions)]
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as ex:
        res = list(ex.map(_session, jobs, chunksize=max(1, n_sessions // (workers * 4))))
    net = np.array([r["net"] for r in res]); staked = np.array([r["staked"] for r in res]); played = np.array([r["played"] for r in res])
    hands = sum(r["hands"] for r in res); mdd = np.array([r["mdd"] for r in res])
    shoes = np.concatenate([r["shoes"] for r in res]) if any(len(r["shoes"]) for r in res) else np.zeros(1)
    n = len(res); total_rounds = n * rounds
    ev_session = net.mean(); se = net.std(ddof=1) / math.sqrt(n) if n > 1 else 0.0
    per_round = net.sum() / total_rounds
    se_round = se / rounds
    unit_ev = net.sum() / max(staked.sum(), 1e-9)
    # std of per-round result estimated from session-level variance (independent sessions)
    sd_round = float(net.std(ddof=1) / math.sqrt(rounds)) if n > 1 else 0.0
    return {
        "policy": policy, "bet_fn": bet_fn, "n_seats": n_seats, "sessions": n, "rounds_per_session": rounds,
        "rank_error": rank_error, "miss_rate": miss_rate, "penetration": penetration or rules.penetration,
        "hands": int(hands), "ev_per_round": float(per_round), "ev_per_round_ci95": [float(per_round - 1.96 * se_round), float(per_round + 1.96 * se_round)],
        "ev_per_unit_staked": float(unit_ev), "ev_per_hand": float(net.sum() / max(hands, 1)),
        "ev_per_shoe": float(shoes.mean()), "shoes": int(len(shoes)),
        "std_per_round": sd_round, "var_per_round": sd_round ** 2,
        "mean_stake_per_round": float(staked.sum() / max(played.sum(), 1)), "sit_out_fraction": float(1 - played.sum() / total_rounds),
        "final_bankroll_mean": float(np.mean([r["final"] for r in res])), "final_bankroll_p05": float(np.percentile([r["final"] for r in res], 5)),
        "final_bankroll_p95": float(np.percentile([r["final"] for r in res], 95)),
        "risk_of_ruin": float(np.mean([r["ruined"] for r in res])), "loss_limit_hit": float(np.mean([r["limit"] for r in res])),
        "max_drawdown_p50": float(np.percentile(mdd, 50)), "max_drawdown_p95": float(np.percentile(mdd, 95)),
        "max_drawdown_max": float(mdd.max()), "seconds": time.perf_counter() - t0,
        "rounds_per_sec": total_rounds / (time.perf_counter() - t0), "seed": seed,
    }


def run_backtest(rules, policy="basic", rounds=200_000, n_seats=1, bet_fn="flat", bet_params=None, seed=0, workers=4, chunks=None):
    """Compatibility wrapper used by the API: independent sessions of flat/ramp play."""
    chunks = chunks or workers * 4
    return run_sessions(rules, policy, bet_fn, bet_params, n_sessions=chunks, rounds=max(rounds // chunks, 1),
                        n_seats=n_seats, bankroll0=1e6, seed=seed, workers=workers)
