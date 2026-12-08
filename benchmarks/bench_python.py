"""Python-side latency benchmarks (cold start and warm; p50/p95/p99) -> docs/benchmarks_python.json.
Nothing here is estimated: every number is measured on the machine that runs it."""
from __future__ import annotations
import json, os, platform, subprocess, sys, time, pathlib
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def stats(ms):
    a = np.asarray(ms)
    return {"n": len(a), "p50": float(np.percentile(a, 50)), "p95": float(np.percentile(a, 95)), "p99": float(np.percentile(a, 99)), "mean": float(a.mean())}


def timeit(fn, n=300, warm=20):
    for _ in range(warm): fn()
    out = []
    for _ in range(n):
        t = time.perf_counter_ns(); fn(); out.append((time.perf_counter_ns() - t) / 1e6)
    return stats(out)


def cold_start():
    code = ("import time;t=time.perf_counter();import numpy as np;from decision_engine.dealer import dealer_distribution;"
            "dealer_distribution(np.array([32]*9+[128]),6,False,True);print((time.perf_counter()-t)*1000)")
    outs = []
    for _ in range(3):
        outs.append(float(subprocess.check_output([sys.executable, "-c", code], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}).decode().strip()))
    return {"import_plus_first_dealer_call_ms_runs": outs}


def main():
    import numpy as np
    from rule_profiles.profile import RuleProfile
    from decision_engine.dealer import dealer_distribution
    from decision_engine.ev import evaluate_actions
    from decision_engine.basic import BasicStrategy
    from decision_engine.engine import DecisionEngine, DecisionRequest
    from sidebet_engine import core
    from shoe_tracker.tracker import ShoeTracker
    from shoe_tracker.events import Event, EType
    from shoe_tracker.composition import Composition
    R = RuleProfile(); c10 = np.array([32] * 9 + [128]); res = {"machine": {"platform": platform.platform(), "python": sys.version.split()[0], "cpus": os.cpu_count()}}
    res["cold_start"] = cold_start()
    res["dealer_distribution_ms"] = timeit(lambda: dealer_distribution(c10, 6, False, True), 2000)
    hand_sets = [([10, 6], 10), ([10, 2], 4), ([5, 6], 6), ([9, 7], 1), ([1, 7], 2)]
    def l3(depth):
        def f():
            for h, u in hand_sets:
                c = c10.copy(); c[u - 1] -= 1
                for v in h: c[v - 1] -= 1
                evaluate_actions(R, h, u, c, depth=depth)
        return f
    res["ev_solver_5_hands_depth3_ms"] = timeit(l3(3), 40, 3)
    res["ev_solver_5_hands_depth8_ms"] = timeit(l3(8), 10, 1)
    bs = BasicStrategy(R)
    res["level1_basic_lookup_ms"] = timeit(lambda: bs.action([10, 6], 10), 5000)
    eng = DecisionEngine(R)
    req = DecisionRequest(hand=[10, 6], up=10, counts10=list(c10 - np.array([0, 0, 0, 0, 0, 1, 0, 0, 0, 3])), hi_lo_tc=1.0, max_level=3, budget_ms=40)
    res["engine_decide_L3_budget40_ms"] = timeit(lambda: eng.decide(req), 100, 5)
    fresh = Composition.fresh(8).counts
    res["sidebet_perfect_pairs_ms"] = timeit(lambda: core.perfect_pairs(fresh), 1000)
    res["sidebet_21p3_ms"] = timeit(lambda: core.twentyone_plus_three(fresh), 300)
    tr = ShoeTracker(R, fresh_start=True); k = [0]
    def upd():
        i = k[0]; k[0] += 1
        if i % 380 == 0: tr.submit(Event(EType.NEW_SHOE))
        tr.submit(Event(EType.CARD, round_id=i, seat=0, slot=0, rank=(i * 7) % 13, suit=(i * 3) % 4))
    res["shoe_update_per_card_ms"] = timeit(upd, 3000, 10)
    # vision per frame (detect + track) and per crop
    import cv2
    from vision.video import frames_for_rounds, VideoCfg, FrameGate
    from vision.detect import detect
    from vision.track import CardTracker
    from vision import classify as C
    frames = [f for f, _ in frames_for_rounds([[(0, 0, 12, 0), (-1, 0, 3, 1), (0, 1, 9, 2), (1, 0, 0, 3), (1, 1, 5, 2)]], VideoCfg(style=5, seed=1))]
    busy = frames[40:60]
    res["vision"] = {}
    for kind in ("template", "onnx"):
        clf = C.default_classifier(kind)
        out = []
        for f in busy * 10:
            t = time.perf_counter_ns(); d = detect(f, clf); out.append((time.perf_counter_ns() - t) / 1e6)
        res["vision"][f"detect_frame_960x540_{kind}_ms"] = stats(out)
    clf = C.default_classifier("onnx"); trk = CardTracker(min_conf=clf.min_conf)
    gate = FrameGate(); t = time.perf_counter(); n = 0; last = []
    for f in frames * 3:
        if gate.changed(f) or not last: last = detect(f, clf)
        trk.update(last); n += 1
    res["vision"]["pipeline_with_frame_gate_fps"] = n / (time.perf_counter() - t)
    res["vision"]["frames_skipped_fraction"] = gate.skipped / gate.total
    # API in-process (JSON + validation + engine)
    os.environ["BJLAB_DB"] = str(ROOT / "docs" / ".bench.sqlite3")
    from fastapi.testclient import TestClient
    from backend.app import app
    cl = TestClient(app); sid = cl.post("/sessions", json={"fresh_start": True}).json()["session_id"]
    res["api_decision_roundtrip_ms"] = timeit(lambda: cl.post("/analysis/decision", json={"session_id": sid, "hand": [10, 6], "up": 10, "budget_ms": 20}), 100, 5)
    res["api_sidebets_roundtrip_ms"] = timeit(lambda: cl.post("/analysis/sidebets", json={"session_id": sid}), 60, 3)
    try: os.remove(ROOT / "docs" / ".bench.sqlite3")
    except OSError: pass
    # simulator throughput
    from simulator.game import Game, Bets, BasicPolicy
    g = Game(R, seed=1); pol = BasicPolicy(R); t = time.perf_counter(); N = 100_000
    for _ in range(N): g.play_round([Bets(1.0)], pol)
    res["simulator_rounds_per_sec_single_core"] = N / (time.perf_counter() - t)
    (ROOT / "docs" / "benchmarks_python.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
