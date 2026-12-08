"""Reproducible backtesting studies -> docs/backtest_results.json (all numbers come from real runs)."""
from __future__ import annotations
import json, sys, time, pathlib
import numpy as np
from rule_profiles.profile import RuleProfile
from .runner import run_sessions

OUT = pathlib.Path(__file__).resolve().parent.parent / "docs" / "backtest_results.json"
R = RuleProfile()
S, N = 300, 20_000          # sessions x rounds per session = 6M rounds per configuration


def save(res):
    OUT.write_text(json.dumps(res, indent=1))


def row(r):
    return {k: r[k] for k in ("policy", "bet_fn", "n_seats", "rank_error", "miss_rate", "penetration", "sessions", "rounds_per_session",
                              "ev_per_round", "ev_per_round_ci95", "ev_per_unit_staked", "ev_per_hand", "ev_per_shoe", "std_per_round",
                              "mean_stake_per_round", "sit_out_fraction", "final_bankroll_mean", "final_bankroll_p05", "final_bankroll_p95",
                              "risk_of_ruin", "max_drawdown_p50", "max_drawdown_p95", "rounds_per_sec", "seconds", "seed")}


def main(which=("validate", "compare", "seats", "penetration", "oos", "noise", "tracker")):
    res = json.loads(OUT.read_text()) if OUT.exists() else {}
    t0 = time.time()
    if "validate" in which:
        r = run_sessions(R, "basic", "flat", None, n_sessions=100, rounds=240_000, bankroll0=1e7, seed=7)
        res["validate_basic_flat_24M"] = row(r); save(res); print("validate", r["ev_per_round"], r["ev_per_round_ci95"], flush=True)
    if "compare" in which:
        cfg = [("basic", "flat", {}), ("hilo", "flat", {}), ("hilo", "hilo_ramp", {}), ("hilo", "hilo_wong", {}),
               ("hilo", "composition_half_kelly", {}), ("hilo", "composition_kelly", {}),
               ("hilo", "composition_constrained", {}), ("hilo", "composition_uncertainty", {})]
        res["compare_1seat_bankroll1000"] = []
        for pol, bf, bp in cfg:
            r = run_sessions(R, pol, bf, bp, n_sessions=S, rounds=N, bankroll0=1000.0, seed=11)
            res["compare_1seat_bankroll1000"].append(row(r)); save(res); print("compare", pol, bf, round(r["ev_per_round"] * 100, 3), "ruin", r["risk_of_ruin"], flush=True)
    if "seats" in which:
        res["seats_hilo_wong"] = []
        for k in (1, 2, 3, 5, 7):
            r = run_sessions(R, "hilo", "hilo_wong", {}, n_sessions=S, rounds=N // 2, n_seats=k, bankroll0=1000.0, seed=21)
            res["seats_hilo_wong"].append(row(r)); save(res); print("seats", k, round(r["ev_per_round"] * 100, 3), flush=True)
    if "penetration" in which:
        res["penetration_hilo_ramp"] = []
        for pen in (0.4, 0.5, 0.65, 0.75, 0.85):
            r = run_sessions(R, "hilo", "hilo_ramp", {}, n_sessions=S, rounds=N, bankroll0=1000.0, seed=31, penetration=pen)
            res["penetration_hilo_ramp"].append(row(r)); save(res); print("pen", pen, round(r["ev_per_round"] * 100, 3), flush=True)
    if "oos" in which:
        grid = [(ms, sl) for ms in (4, 8, 12) for sl in (0.5, 1.0, 2.0)]
        ins = []
        for ms, sl in grid:
            r = run_sessions(R, "hilo", "hilo_ramp", {"max_spread": ms, "slope": sl}, n_sessions=150, rounds=N, bankroll0=1000.0, seed=41)
            ins.append((r["ev_per_round"], ms, sl)); print("oos-train", ms, sl, round(r["ev_per_round"] * 100, 3), flush=True)
        best = max(ins); ms, sl = best[1], best[2]
        test = run_sessions(R, "hilo", "hilo_ramp", {"max_spread": ms, "slope": sl}, n_sessions=S, rounds=N, bankroll0=1000.0, seed=4242)
        res["out_of_sample"] = {"grid": [{"ev_in_sample": e, "max_spread": a, "slope": b} for e, a, b in ins], "selected": {"max_spread": ms, "slope": sl},
                                "in_sample_ev": best[0], "out_of_sample": row(test)}
        save(res); print("oos selected", ms, sl, "in", best[0], "out", test["ev_per_round"], flush=True)
    if "noise" in which:
        res["recognition_noise_hilo_ramp"] = []
        for re_, ms_ in ((0, 0), (0.01, 0), (0.02, 0), (0.05, 0), (0, 0.02), (0, 0.05), (0.02, 0.02)):
            r = run_sessions(R, "hilo", "hilo_ramp", {}, n_sessions=S, rounds=N, bankroll0=1000.0, seed=51, rank_error=re_, miss_rate=ms_)
            res["recognition_noise_hilo_ramp"].append(row(r)); save(res); print("noise", re_, ms_, round(r["ev_per_round"] * 100, 3), flush=True)
    if "tracker" in which:
        from .sensitivity import tracker_error_study
        grid = ((0, 0), (0.001, 0), (0.005, 0), (0.01, 0), (0.02, 0), (0, 0.01), (0, 0.05), (0.01, 0.02))
        res["tracker_error_study"] = [tracker_error_study(R, re_, ms_, rounds=4000, seed=5, operator=op) for op in ("resume_unknown", "naive_new_shoe") for re_, ms_ in grid]
        save(res); print("tracker study done", flush=True)
    res["_meta"] = {"total_seconds": time.time() - t0, "rules": R.name}
    save(res)


if __name__ == "__main__":
    main(tuple(sys.argv[1:]) or ("validate", "compare", "seats", "penetration", "oos", "noise", "tracker"))
