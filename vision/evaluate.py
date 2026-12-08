"""Honest, separated evaluation: crops (per method), per-event (video), whole shoe (composition)."""
from __future__ import annotations
import json, sys, time, pathlib
import numpy as np, cv2
from rule_profiles.profile import RuleProfile
from simulator.game import Game, Bets, BasicPolicy
from shoe_tracker.tracker import ShoeTracker
from shoe_tracker.events import Event, EType
from . import classify as C
from .dataset import make_split
from .render import TEST_STYLES
from .detect import detect
from .track import CardTracker
from .video import frames_for_rounds, VideoCfg, FrameGate, FRAME_W


def pct(v, q): return float(np.percentile(v, q))


def eval_crops(n=3000, seed=99, strength=1.0):
    d = make_split(n, TEST_STYLES, seed, strength)
    out = {}
    for kind in ("template", "onnx"):
        clf = C.default_classifier(kind)
        rp = d["R"]; sp = d["S"]
        pr_r, pr_s, lat = [], [], []
        for i in range(len(rp)):
            t = time.perf_counter()
            pr, ps = clf.predict(rp[i].reshape(C.PS, C.PS), sp[i][:-1].reshape(C.PS, C.PS), bool(sp[i][-1]))
            lat.append((time.perf_counter() - t) * 1e3)
            pr_r.append(int(pr.argmax())); pr_s.append(int(ps.argmax()))
        pr_r, pr_s = np.array(pr_r), np.array(pr_s)
        ra, sa = float((pr_r == d["r"]).mean()), float((pr_s == d["s"]).mean())
        both = float(((pr_r == d["r"]) & (pr_s == d["s"])).mean())
        out[clf.name] = {"rank_acc": ra, "suit_acc": sa, "card_acc": both, "n": len(rp),
                         "latency_ms_p50": pct(lat, 50), "latency_ms_p95": pct(lat, 95), "latency_ms_p99": pct(lat, 99),
                         "per_rank_errors": {C_i: int(((pr_r != d["r"]) & (d["r"] == C_i)).sum()) for C_i in range(13)}}
    return out


def rounds_from_simulator(n_rounds, seed, n_seats=3):
    g = Game(RuleProfile(), seed=seed); pol = BasicPolicy(g.rules); rounds = []
    for _ in range(n_rounds):
        o = g.play_round([Bets(1.0) for _ in range(n_seats)], pol)
        cards = [(seat, slot, r, s) for (_, seat, slot, r, s) in o["events"]
                 if not (seat == -1 and slot == 1 and False)]
        rounds.append(cards)
    return rounds


def run_video(rounds, clf, cfg: VideoCfg, gate=True):
    """Full pipeline: frames -> gate -> detect -> track -> tracker events -> ShoeTracker."""
    trk = CardTracker(min_conf=clf.min_conf, zones=[(0, 0, FRAME_W, 190, -1)] + [(FRAME_W / cfg.n_seats * i, 190, FRAME_W / cfg.n_seats * (i + 1), 540, i) for i in range(cfg.n_seats)])
    shoe = ShoeTracker(RuleProfile(), fresh_start=True)
    g = FrameGate() if gate else None
    lat = []; last = []; n = 0
    emitted = []
    for frame, _truth in frames_for_rounds(rounds, cfg):
        n += 1; t = time.perf_counter()
        if g is None or g.changed(frame) or not last:
            last = detect(frame, clf)
        evs = trk.update(last, ts=n / 30.0)
        for e in evs:
            shoe.submit(e)
            if e.type == EType.CARD: emitted.append(e)
        lat.append((time.perf_counter() - t) * 1e3)
    return emitted, shoe, lat, (g.skipped if g else 0), n


def eval_video(n_rounds=12, seed=5, kind="template", style=5, occlusion=0.0):
    rounds = rounds_from_simulator(n_rounds, seed)
    truth = [(rid, r, s) for rid, cards in enumerate(rounds, 1) for (_, _, r, s) in cards]
    clf = C.default_classifier(kind)
    cfg = VideoCfg(style=style, seed=seed, occlusion_rate=occlusion)
    em, shoe, lat, skipped, nframes = run_video(rounds, clf, cfg)
    # event-level scoring: multiset match per round (event order inside a round may differ)
    from collections import Counter
    tp = fp = fn = 0
    for rid, cards in enumerate(rounds, 1):
        want = Counter((r, s) for (_, _, r, s) in cards)
        got = Counter((e.rank, e.suit) for e in em if e.round_id == rid)
        inter = sum((want & got).values()); tp += inter; fn += sum(want.values()) - inter; fp += sum(got.values()) - inter
    truth_counts = np.full((13, 4), 8, dtype=int)
    for (_, r, s) in truth: truth_counts[r, s] -= 1
    est = shoe.shoe.comp.counts
    return {"method": kind, "style": style, "rounds": n_rounds, "frames": nframes, "frames_skipped": skipped,
            "cards_true": len(truth), "cards_events": len(em), "event_precision": tp / max(tp + fp, 1),
            "event_recall": tp / max(tp + fn, 1), "false_positives": fp, "false_negatives": fn,
            "composition_abs_error_cards": int(np.abs(est - truth_counts).sum()),
            "tracker_state": shoe.state.value, "reliability": shoe.reliability().level.value,
            "frame_ms_p50": pct(lat, 50), "frame_ms_p95": pct(lat, 95), "frame_ms_p99": pct(lat, 99)}


if __name__ == "__main__":
    res = {"crops_test_unseen_styles": eval_crops(), "crops_hard": eval_crops(1500, 7, 1.6),
           "video": [eval_video(8, 5, k, st) for k in ("template", "onnx") for st in (5, 6)]}
    (pathlib.Path(__file__).resolve().parent.parent / "docs" / "vision_eval.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))
