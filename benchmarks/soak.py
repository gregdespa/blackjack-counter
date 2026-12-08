"""Accelerated memory soak: simulator -> ShoeTracker for many rounds, RSS sampled along the way.
Run twice: WITHOUT compaction (journal + archived shoes grow linearly, by design) and WITH periodic compaction
(memory must plateau). Slope is fitted on the second half of the run to exclude warm-up."""
from __future__ import annotations
import gc, json, os, sys, time, pathlib
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from rule_profiles.profile import RuleProfile
from simulator.game import Game, Bets, BasicPolicy
from shoe_tracker.tracker import ShoeTracker
from shoe_tracker.events import Event, EType


def rss_mb():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS"): return int(line.split()[1]) / 1024
    return float("nan")


def run(rounds, sample_every, compact_every):
    R = RuleProfile(); g = Game(R, seed=3); pol = BasicPolicy(R); tr = ShoeTracker(R, fresh_start=True)
    gc.collect(); base = rss_mb(); samples = []; t0 = time.time(); events = 0
    for i in range(1, rounds + 1):
        if g.need_shuffle():
            for k in ("shuffle_animation", "tray_merge", "shoe_loaded"): tr.submit(Event(EType.SIGNAL, payload={"kind": k}))
        o = g.play_round([Bets(1.0) for _ in range(3)], pol)
        for (rid, seat, slot, r, s) in o["events"]:
            tr.submit(Event(EType.CARD, round_id=rid, seat=seat, slot=slot, rank=r, suit=s)); events += 1
        tr.submit(Event(EType.ROUND_END, round_id=g.round_id)); tr.snapshot()
        if compact_every and i % compact_every == 0: tr.compact(keep_shoes=3)
        if i % sample_every == 0:
            gc.collect(); samples.append({"rounds": i, "events": events, "rss_mb": rss_mb(), "journal": len(tr.journal.events), "archived_shoes": len(tr.archive)})
    half = samples[len(samples) // 2:]
    x = np.array([s["events"] for s in half], float); y = np.array([s["rss_mb"] for s in half], float)
    slope = float(np.polyfit(x, y, 1)[0] * 1e6)
    return {"compaction_every_rounds": compact_every, "rounds": rounds, "events": events, "seconds": time.time() - t0, "rss_baseline_mb": base,
            "rss_final_mb": samples[-1]["rss_mb"], "rss_peak_mb": float(max(s["rss_mb"] for s in samples)),
            "mb_per_million_events_second_half": slope, "final_journal_events": samples[-1]["journal"], "final_archived_shoes": samples[-1]["archived_shoes"], "samples": samples}


def main(rounds=200_000, sample_every=20_000):
    res = {"no_compaction": run(rounds, sample_every, 0), "with_compaction": run(rounds, sample_every, 5000),
           "human_pace_note": "about 1000 events/hour (1 round / 30 s, 3 seats): memory growth without compaction is a few MB per 8 h"}
    (ROOT / "docs" / "soak_python.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: ({kk: vv for kk, vv in v.items() if kk != "samples"} if isinstance(v, dict) else v) for k, v in res.items()}, indent=1))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200_000)
