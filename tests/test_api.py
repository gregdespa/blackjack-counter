import os, tempfile, time
os.environ["BJLAB_DB"] = os.path.join(tempfile.mkdtemp(), "t.sqlite3")
import numpy as np, pytest
from fastapi.testclient import TestClient
from backend.app import app

c = TestClient(app)

def mk(fresh=True, **kw):
    r = c.post("/sessions", json={"fresh_start": fresh, **kw}); assert r.status_code == 200, r.text
    return r.json()["session_id"]

def card(sid, rank, suit, seat=0, slot=0, rnd=1, conf=1.0):
    return c.post("/events", json={"session_id": sid, "events": [{"type": "CARD", "rank": rank, "suit": suit, "seat": seat, "slot": slot, "round_id": rnd, "confidence": conf}]}).json()

def test_health_config_metrics():
    assert c.get("/health").json()["status"] == "ok"
    cfg = c.get("/config").json(); assert "8D-S17-DAS-3:2" in cfg["profiles"] and cfg["sidebets"]["perfect_pairs"]["verified"]
    assert "latency_ms" in c.get("/metrics").json()

def test_decision_flow_with_versioning_and_staleness():
    sid = mk()
    for i, (r, s_) in enumerate([(9, 0), (5, 1), (9, 2)]): card(sid, r, s_, seat=0 if i < 2 else -1, slot=i)
    snap = c.get(f"/sessions/export?session_id={sid}").json()["snapshot"]
    d = c.post("/analysis/decision", json={"session_id": sid, "hand": [10, 6], "up": 10, "state_version": snap["version"], "round_id": 1}).json()
    assert d["action"] in ("HIT", "STAND", "SURRENDER") and d["state_version"] == snap["version"] and d["shoe_id"] == snap["shoe_id"]
    assert d["color"] in ("orange", "green", "red") and d["level"] >= 1
    card(sid, 0, 0, seat=1, slot=0)                                   # new card -> previous version is obsolete
    stale = c.post("/analysis/decision", json={"session_id": sid, "hand": [10, 6], "up": 10, "state_version": snap["version"]}).json()
    assert stale["stale"] is True

def test_validation_rejects_bad_input():
    sid = mk()
    assert c.post("/events", json={"session_id": sid, "events": [{"type": "CARD", "rank": 99, "suit": 0}]}).status_code == 422
    assert c.post("/events", json={"session_id": sid, "events": [{"type": "CARD"}]}).status_code == 422
    assert c.post("/analysis/decision", json={"session_id": sid, "hand": [], "up": 10}).status_code == 422
    assert c.post("/analysis/decision", json={"session_id": "nope", "hand": [1], "up": 5}).status_code == 404
    assert c.post("/sessions", json={"schema_version": 2}).status_code == 422

def test_new_shoe_confirm_undo_and_correction():
    sid = mk()
    for i in range(30): card(sid, i % 13, i % 4, seat=i % 5, slot=0, rnd=i)
    s1 = c.post("/shoe/reset", json={"session_id": sid, "action": "new_shoe"}).json()["snapshot"]
    assert s1["observed"] == 0 and s1["counts"]["hi_lo"]["running"] == 0 and s1["archived_shoes"] == 1
    s2 = c.post("/shoe/reset", json={"session_id": sid, "action": "undo"}).json()["snapshot"]
    assert s2["observed"] == 30
    r = c.post("/events/correct", json={"session_id": sid, "target_event_id": 0, "rank": 6, "suit": 3}).json()["snapshot"]
    assert r["composition"][6][3] == 6 and r["composition"][0][0] == 8   # i=19 is already a 7D, correction removes a 2nd one; the AS comes back

def test_sidebets_endpoint_exact_values_and_uncertainty():
    sid = mk()
    r = c.post("/analysis/sidebets", json={"session_id": sid}).json()["bets"]
    assert r["perfect_pairs"]["house_edge"] == pytest.approx(0.0410, abs=3e-4)
    assert r["21+3"]["house_edge"] == pytest.approx(0.0370, abs=5e-4)
    c.post("/events", json={"session_id": sid, "events": [{"type": "MARK_UNKNOWN", "payload": {"n": 40}}]})
    r2 = c.post("/analysis/sidebets", json={"session_id": sid, "bets": ["perfect_pairs", "top_3"]}).json()["bets"]
    assert r2["perfect_pairs"]["uncertainty"]["std"] > 0 and "error" in r2["top_3"]

def test_allocation_endpoint_and_indeterminate_midshoe():
    sid = mk(fresh=True)
    a = c.post("/analysis/allocation", json={"session_id": sid, "n_seats": 2, "n_rounds": 1500, "bankroll": 5000, "max_bet": 50}).json()
    assert a["allocation"]["exposure"] <= 5000 and a["allocation"]["total_stake"] >= 0 and len(a["seat_correlation"]) == 2
    mid = mk(fresh=False); card(mid, 3, 1)
    b = c.post("/analysis/allocation", json={"session_id": mid}).json()
    assert b["status"] == "INDETERMINATE"

def test_websocket_pushes_snapshots():
    sid = mk()
    with c.websocket_connect(f"/ws/session/{sid}") as ws:
        first = ws.receive_json(); assert first["type"] == "snapshot" and first["schema_version"] == 1
        card(sid, 4, 0)
        msg = ws.receive_json(); assert msg["snapshot"]["observed"] == 1

def test_level4_async_job_and_cancellation_on_new_card():
    sid = mk()
    d = c.post("/analysis/decision", json={"session_id": sid, "hand": [10, 6], "up": 10, "max_level": 4}).json()
    assert "level4_job" in d
    for _ in range(50):
        j = c.get(f"/simulation/results?job_id={d['level4_job']}").json()
        if j["status"] != "running": break
        time.sleep(0.1)
    assert j["status"] in ("done", "cancelled")

def test_simulation_job():
    j = c.post("/simulation/run", json={"rounds": 20000, "seed": 3}).json()["job_id"]
    for _ in range(100):
        r = c.get(f"/simulation/results?job_id={j}").json()
        if r["status"] != "running": break
        time.sleep(0.2)
    assert r["status"] == "done" and r["result"]["sessions"] > 0 and r["result"]["hands"] > 0 and "ev_per_round_ci95" in r["result"]

def test_export_roundtrip():
    sid = mk(); card(sid, 2, 2)
    e = c.get(f"/sessions/export?session_id={sid}").json()
    assert e["journal"][0]["type"] == "CARD" and e["snapshot"]["observed"] == 1


def test_video_analysis_endpoint_recovers_cards_from_an_mp4():
    import tempfile, pathlib
    from vision.video import frames_for_rounds, VideoCfg, write_mp4
    cards = [(0, 0, 12, 0), (-1, 0, 3, 1), (0, 1, 9, 2), (1, 0, 0, 3)]
    cfg = VideoCfg(style=6, seed=1)
    p = pathlib.Path(tempfile.mkdtemp()) / "t.mp4"
    write_mp4(p, (f for f, _ in frames_for_rounds([cards], cfg)))
    with open(p, "rb") as f:
        r = c.post("/vision/analyze?n_seats=3", files={"file": ("t.mp4", f, "video/mp4")})
    assert r.status_code == 200, r.text
    d = r.json()
    got = sorted((e["rank"], e["suit"]) for e in d["events"] if e["type"] == "CARD")
    assert got == sorted((r_, s_) for _, _, r_, s_ in cards), got
    assert d["skipped"] > 0 and d["frames"] > 50
