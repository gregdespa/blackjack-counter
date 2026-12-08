"""Blackjack Vision Lab - local API (FastAPI). Only light structured messages, never video frames."""
from __future__ import annotations
import asyncio, json, os, sqlite3, threading, time, uuid, queue, collections
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator

from rule_profiles.profile import RuleProfile, PRESETS
from shoe_tracker.tracker import ShoeTracker
from shoe_tracker.events import Event, EType
from shoe_tracker.composition import Composition
from decision_engine.engine import DecisionEngine, DecisionRequest
from decision_engine.level4 import level4, counts10_of
from decision_engine.ev import Cancelled
from sidebet_engine.registry import REGISTRY, price
from sidebet_engine import core as sb_core
from uncertainty_engine.montecarlo import propagate
from multi_hand_engine.joint import estimate_joint
from bankroll_simulator.allocation import AllocationInput, allocate
from backtesting.runner import run_backtest

SCHEMA = 1
DB_PATH = os.environ.get("BJLAB_DB", "/data/bjlab.sqlite3" if os.path.isdir("/data") else "bjlab.sqlite3")
app = FastAPI(title="Blackjack Vision Lab API", version="1.0.0",
              description="Local-only analysis API for authorised simulators/videos. No automation of real-money play.")
app.add_middleware(CORSMiddleware, allow_origins=[], allow_origin_regex=r"^(chrome-extension://[a-z]+|http://(localhost|127\.0\.0\.1)(:\d+)?)$",
                   allow_methods=["*"], allow_headers=["*"])

# ------------------------------------------------------------------ metrics
LAT: dict[str, collections.deque] = collections.defaultdict(lambda: collections.deque(maxlen=2000))
COUNTERS: collections.Counter = collections.Counter()
STARTED = time.time()


@app.middleware("http")
async def _timing(request, call_next):
    t = time.perf_counter(); resp = await call_next(request)
    LAT[request.url.path].append((time.perf_counter() - t) * 1000); COUNTERS["requests"] += 1
    return resp


# --------------------------------------------------------------- persistence
class Store:
    """SQLite writes happen on a background thread: request handlers never wait on disk."""
    def __init__(self, path):
        self.path = path; self.q: queue.Queue = queue.Queue(maxsize=10000)
        con = sqlite3.connect(path); con.execute("PRAGMA journal_mode=WAL")
        con.execute("create table if not exists sessions(id text primary key, rules text, created real)")
        con.execute("create table if not exists events(session text, idx integer, body text)")
        con.commit(); con.close()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        con = sqlite3.connect(self.path)
        while True:
            item = self.q.get()
            try:
                batch = [item]
                while len(batch) < 200:
                    try: batch.append(self.q.get_nowait())
                    except queue.Empty: break
                for sql, args in batch: con.execute(sql, args)
                con.commit()
            except Exception:
                COUNTERS["db_errors"] += 1

    def put(self, sql, args):
        try: self.q.put_nowait((sql, args))
        except queue.Full: COUNTERS["db_dropped"] += 1       # bounded queue: never block / grow


STORE: Store | None = None
def store() -> Store:
    global STORE
    if STORE is None: STORE = Store(DB_PATH)
    return STORE


# ----------------------------------------------------------------- sessions
class Session:
    def __init__(self, rules: RuleProfile, fresh_start: bool, n_seats: int):
        self.id = uuid.uuid4().hex[:10]
        self.rules = rules; self.n_seats = n_seats
        self.tracker = ShoeTracker(rules, fresh_start=fresh_start, session_id=self.id[:6])
        self.engine = _engine(rules)
        self.subs: list[asyncio.Queue] = []; self.lock = threading.RLock()
        self.l4_version = -1


_ENGINES: dict[str, DecisionEngine] = {}
def _engine(rules: RuleProfile) -> DecisionEngine:
    k = rules.key()
    if k not in _ENGINES: _ENGINES[k] = DecisionEngine(rules)
    return _ENGINES[k]

SESSIONS: dict[str, Session] = {}
POOL = ThreadPoolExecutor(max_workers=4)
JOBS: dict[str, dict] = {}


def _sess(sid: str) -> Session:
    s = SESSIONS.get(sid)
    if not s: raise HTTPException(404, "unknown session")
    return s


async def _publish(s: Session, kind: str, payload: dict):
    msg = json.dumps({"schema_version": SCHEMA, "type": kind, **payload}, default=_js)
    for q in list(s.subs):
        try: q.put_nowait(msg)
        except asyncio.QueueFull: pass


def _js(o):
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating,)): return float(o)
    if isinstance(o, np.ndarray): return o.tolist()
    raise TypeError(type(o))


# ------------------------------------------------------------------- models
class Versioned(BaseModel):
    schema_version: Literal[1] = 1


class SessionIn(Versioned):
    profile: str = "8D-S17-DAS-3:2"
    rules: dict | None = None
    fresh_start: bool = False
    n_seats: int = Field(1, ge=1, le=7)


class EventIn(BaseModel):
    type: EType
    ts: float = 0.0
    round_id: int = 0
    seat: int = -1
    slot: int = -1
    rank: int = Field(-1, ge=-1, le=12)
    suit: int = Field(-1, ge=-1, le=3)
    confidence: float = Field(1.0, ge=0, le=1)
    provenance: str = "manual"
    payload: dict = {}

    @field_validator("rank")
    @classmethod
    def _card_needs_rank(cls, v, info):
        return v


class EventsIn(Versioned):
    session_id: str
    events: list[EventIn] = Field(max_length=500)


class CorrectIn(Versioned):
    session_id: str
    target_event_id: int
    rank: int | None = Field(None, ge=0, le=12)
    suit: int | None = Field(None, ge=0, le=3)
    void: bool = False


class DecisionIn(Versioned):
    session_id: str
    hand: list[int] = Field(min_length=1, max_length=12)
    up: int = Field(ge=1, le=10)
    state_version: int | None = None
    round_id: int = 0
    first_decision: bool = True
    can_double: bool = True
    can_split: bool = True
    can_surrender: bool = True
    budget_ms: float = Field(40.0, ge=1, le=5000)
    max_level: int = Field(3, ge=1, le=4)
    counts10: list[int] | None = None


class SidebetIn(Versioned):
    session_id: str | None = None
    counts: list[list[int]] | None = None
    bets: list[str] = ["perfect_pairs", "21+3"]
    pays: dict[str, dict[str, float]] = {}
    n_samples: int = Field(100, ge=1, le=2000)


class AllocIn(Versioned):
    session_id: str
    n_seats: int = Field(1, ge=1, le=7)
    bankroll: float = Field(1000, gt=0)
    min_bet: float = Field(1, ge=0)
    max_bet: float = Field(100, gt=0)
    kappa: float = Field(0.5, gt=0, le=1)
    exposure_cap: float | None = None
    reserve_double: float = 1.0
    reserve_split: float = 0.0
    include_sidebets: bool = True
    n_rounds: int = Field(6000, ge=500, le=200000)
    z: float = 1.0


class SimIn(Versioned):
    profile: str = "8D-S17-DAS-3:2"
    policy: Literal["basic", "hilo"] = "basic"
    rounds: int = Field(200000, ge=1000, le=5_000_000)
    n_seats: int = Field(1, ge=1, le=7)
    bet_fn: Literal["flat", "hilo_ramp"] = "flat"
    bet_params: dict = {}
    seed: int = 0


# ----------------------------------------------------------------- endpoints
@app.get("/health")
def health():
    return {"status": "ok", "schema_version": SCHEMA, "uptime_s": time.time() - STARTED,
            "sessions": len(SESSIONS)}


def _pct(v, q): return float(np.percentile(v, q)) if len(v) else None


@app.get("/metrics")
def metrics():
    return {"counters": dict(COUNTERS), "db_queue": store().q.qsize(),
            "latency_ms": {k: {"n": len(v), "p50": _pct(v, 50), "p95": _pct(v, 95), "p99": _pct(v, 99)}
                           for k, v in LAT.items()}}


@app.get("/config")
def config():
    return {"schema_version": SCHEMA, "profiles": {k: json.loads(v.model_dump_json()) for k, v in PRESETS.items()},
            "sidebets": {k: {"name": d.name, "verified": d.verified, "paytable": d.paytable,
                             "implemented": d.engine is not None, "note": d.note} for k, d in REGISTRY.items()},
            "levels": {"1": "basic strategy", "2": "count deviations", "3": "composition-dependent EV", "4": "uncertainty Monte-Carlo (async)"}}


@app.post("/sessions")
def create_session(body: SessionIn):
    rules = RuleProfile(**body.rules) if body.rules else PRESETS.get(body.profile)
    if rules is None: raise HTTPException(422, f"unknown profile {body.profile}")
    s = Session(rules, body.fresh_start, body.n_seats); SESSIONS[s.id] = s
    store().put("insert into sessions values(?,?,?)", (s.id, rules.model_dump_json(), time.time()))
    return {"schema_version": SCHEMA, "session_id": s.id, "snapshot": s.tracker.snapshot()}


@app.post("/events")
async def post_events(body: EventsIn):
    s = _sess(body.session_id); out = []
    with s.lock:
        for e in body.events:
            if e.type == EType.CARD and (e.rank < 0 or e.suit < 0):
                raise HTTPException(422, "CARD events need rank and suit")
            ev = Event(type=e.type, ts=e.ts, round_id=e.round_id, seat=e.seat, slot=e.slot, rank=e.rank,
                       suit=e.suit, confidence=e.confidence, provenance=e.provenance, payload=e.payload)
            r = s.tracker.submit(ev); out.append(r)
            store().put("insert into events values(?,?,?)", (s.id, ev.id, ev.to_json()))
        # long sessions: events are already persisted in SQLite, so old shoes can be dropped from memory
        if len(s.tracker.archive) > 6: COUNTERS["compacted_events"] += s.tracker.compact(keep_shoes=5)
        snap = s.tracker.snapshot()
    COUNTERS["events"] += len(body.events)
    await _publish(s, "snapshot", {"snapshot": snap})
    return {"schema_version": SCHEMA, "results": out, "version": snap["version"], "shoe_id": snap["shoe_id"],
            "state": snap["state"], "reliability": snap["reliability"]["level"]}


@app.post("/events/correct")
async def correct(body: CorrectIn):
    s = _sess(body.session_id)
    with s.lock:
        if body.target_event_id < 0 or body.target_event_id >= len(s.tracker.journal.events):
            raise HTTPException(404, "unknown event")
        if body.void:
            ev = Event(EType.VOID, payload={"target": body.target_event_id}, provenance="manual")
        else:
            if body.rank is None or body.suit is None: raise HTTPException(422, "rank and suit required")
            ev = Event(EType.CORRECT, payload={"target": body.target_event_id, "rank": body.rank, "suit": body.suit}, provenance="manual")
        s.tracker.submit(ev); snap = s.tracker.snapshot()
        store().put("insert into events values(?,?,?)", (s.id, ev.id, ev.to_json()))
    await _publish(s, "snapshot", {"snapshot": snap})
    return {"schema_version": SCHEMA, "snapshot": snap}


@app.post("/shoe/reset")
async def shoe_reset(body: dict):
    s = _sess(body.get("session_id", "")); kind = body.get("action", "new_shoe")
    m = {"new_shoe": EType.NEW_SHOE, "undo": EType.UNDO_RESET, "shuffle_start": EType.SHUFFLE_START,
         "shuffle_end": EType.SHUFFLE_END, "cancel_shuffle": EType.CANCEL_SHUFFLE, "resume": EType.RESUME}
    if kind not in m: raise HTTPException(422, f"action must be one of {sorted(m)}")
    with s.lock:
        ev = Event(m[kind], provenance="manual"); s.tracker.submit(ev); snap = s.tracker.snapshot()
        store().put("insert into events values(?,?,?)", (s.id, ev.id, ev.to_json()))
    await _publish(s, "snapshot", {"snapshot": snap})
    return {"schema_version": SCHEMA, "snapshot": snap}


@app.post("/shoe/confirm")
async def shoe_confirm(body: dict):
    """Confirm a pending shuffle: shuffle_end (if needed) then NEW_SHOE."""
    s = _sess(body.get("session_id", ""))
    with s.lock:
        for t in (EType.SHUFFLE_END, EType.NEW_SHOE):
            ev = Event(t, provenance="manual"); s.tracker.submit(ev)
            store().put("insert into events values(?,?,?)", (s.id, ev.id, ev.to_json()))
        snap = s.tracker.snapshot()
    await _publish(s, "snapshot", {"snapshot": snap})
    return {"schema_version": SCHEMA, "snapshot": snap}


@app.post("/analysis/decision")
async def decision(body: DecisionIn):
    s = _sess(body.session_id)
    with s.lock:
        snap = s.tracker.snapshot(); version = s.tracker.version
        comp = s.tracker.shoe.comp.counts.copy()
        c10 = body.counts10 or counts10_of(comp).tolist()
        n_unk = snap["unknown_dealt"] + (snap["assumed_dealt_before"] or 0)
    if body.state_version is not None and body.state_version != version:
        return {"schema_version": SCHEMA, "stale": True, "current_version": version, "shoe_id": snap["shoe_id"]}
    req = DecisionRequest(hand=body.hand, up=body.up, counts10=c10, shoe_id=snap["shoe_id"],
                          round_id=body.round_id, state_version=version,
                          hi_lo_tc=snap["counts"]["hi_lo"]["true"], first_decision=body.first_decision,
                          can_double=body.can_double, can_split=body.can_split, can_surrender=body.can_surrender,
                          n_unknown=n_unk, shoe_reliability=snap["reliability"]["level"],
                          max_level=min(body.max_level, 3), budget_ms=body.budget_ms)
    loop = asyncio.get_running_loop()
    cancel = lambda: s.tracker.version != version          # input became obsolete -> abort
    res = await loop.run_in_executor(POOL, lambda: s.engine.decide(req, cancel=cancel, current_version=s.tracker.version))
    out = {"schema_version": SCHEMA, **res.asdict()}
    if body.max_level >= 4:
        job = uuid.uuid4().hex[:8]; JOBS[job] = {"status": "running", "version": version}
        out["level4_job"] = job
        def run4():
            try:
                r = level4(s.rules, body.hand, body.up, comp, n_unk, cancel=cancel, can_double=body.can_double,
                           can_split=body.can_split, can_surrender=body.can_surrender)
                JOBS[job] = {"status": "done", "version": version, "result": r}
                asyncio.run_coroutine_threadsafe(_publish(s, "level4", {"job": job, "state_version": version, "shoe_id": snap["shoe_id"],
                                                                         "round_id": body.round_id, "result": r}), loop)
            except Cancelled:
                JOBS[job] = {"status": "cancelled", "version": version}
        POOL.submit(run4)
    return out


@app.post("/analysis/sidebets")
def sidebets(body: SidebetIn):
    if body.session_id:
        s = _sess(body.session_id); counts = s.tracker.shoe.comp.counts.copy(); snap = s.tracker.snapshot()
        n_unk = snap["unknown_dealt"] + (snap["assumed_dealt_before"] or 0); extra = {"shoe_id": snap["shoe_id"], "state_version": snap["version"]}
    elif body.counts:
        counts = np.array(body.counts, dtype=np.int64)
        if counts.shape != (13, 4) or (counts < 0).any(): raise HTTPException(422, "counts must be a non-negative 13x4 matrix")
        n_unk, extra = 0, {}
    else: raise HTTPException(422, "session_id or counts required")
    fresh = Composition.fresh(8).counts; out = {}
    for b in body.bets:
        d = REGISTRY.get(b)
        if d is None: raise HTTPException(404, f"unknown side bet {b}")
        try: r = price(b, counts, body.pays.get(b))
        except NotImplementedError as e: out[b] = {"error": str(e), "verified": d.verified}; continue
        except ValueError as e: out[b] = {"error": str(e), "verified": d.verified}; continue
        unc = propagate(lambda c, b=b: price(b, c, body.pays.get(b)).ev, counts, n_unk, body.n_samples) if n_unk > 0 else {"std": 0.0, "n_unknown": 0}
        base = price(b, fresh, body.pays.get(b)) if d.verified else None
        out[b] = {**r.to_dict(), "verified": d.verified, "uncertainty": unc,
                  "fresh_shoe_ev": None if base is None else base.ev,
                  "ev_vs_fresh": None if base is None else r.ev - base.ev}
    return {"schema_version": SCHEMA, **extra, "bets": out}


@app.post("/analysis/allocation")
async def allocation(body: AllocIn):
    s = _sess(body.session_id)
    with s.lock:
        comp = s.tracker.shoe.comp.counts.copy(); snap = s.tracker.snapshot()
    if snap["reliability"]["level"] in ("INVALID", "INDETERMINATE"):
        return {"schema_version": SCHEMA, "status": "INDETERMINATE", "reason": snap["reliability"]["reasons"],
                "shoe_id": snap["shoe_id"], "state_version": snap["version"]}
    loop = asyncio.get_running_loop()
    j = await loop.run_in_executor(POOL, lambda: estimate_joint(s.rules, comp, body.n_seats, body.n_rounds, seed=snap["version"]))
    k = body.n_seats
    keep = list(range(3 * k)) if body.include_sidebets else list(range(k))
    a = allocate(AllocationInput(j["mu"][keep], j["cov"][np.ix_(keep, keep)], [j["names"][i] for i in keep],
                                 body.bankroll, body.min_bet, body.max_bet, body.kappa, body.exposure_cap,
                                 body.reserve_double, body.reserve_split, main_idx=list(range(k)),
                                 mu_se=j["se"][keep], z=body.z))
    return {"schema_version": SCHEMA, "shoe_id": snap["shoe_id"], "state_version": snap["version"],
            "reliability": snap["reliability"]["level"], "allocation": a,
            "edges": {j["names"][i]: {"ev_per_unit": float(j["mu"][i]), "se": float(j["se"][i])} for i in keep},
            "seat_correlation": np.round(j["corr"][:k, :k], 3).tolist()}


@app.post("/simulation/run")
def sim_run(body: SimIn):
    rules = PRESETS.get(body.profile)
    if rules is None: raise HTTPException(422, "unknown profile")
    job = uuid.uuid4().hex[:8]; JOBS[job] = {"status": "running"}
    def run():
        try:
            JOBS[job] = {"status": "done", "result": run_backtest(rules, body.policy, body.rounds, body.n_seats, body.bet_fn,
                                                                   body.bet_params, body.seed, workers=2, chunks=4)}
        except Exception as e:
            JOBS[job] = {"status": "error", "error": str(e)}
    POOL.submit(run)
    return {"schema_version": SCHEMA, "job_id": job}


@app.get("/simulation/results")
def sim_results(job_id: str):
    j = JOBS.get(job_id)
    if not j: raise HTTPException(404, "unknown job")
    return {"schema_version": SCHEMA, "job_id": job_id, **j}


@app.get("/sessions/export")
def export(session_id: str):
    s = _sess(session_id)
    return {"schema_version": SCHEMA, "session_id": s.id, "rules": json.loads(s.rules.model_dump_json()),
            "journal": [json.loads(e.to_json()) for e in s.tracker.journal.events], "snapshot": s.tracker.snapshot()}


@app.websocket("/ws/session/{sid}")
async def ws(websocket: WebSocket, sid: str):
    s = SESSIONS.get(sid)
    await websocket.accept()
    if not s:
        await websocket.close(code=4404); return
    q: asyncio.Queue = asyncio.Queue(maxsize=64); s.subs.append(q)
    try:
        await websocket.send_text(json.dumps({"schema_version": SCHEMA, "type": "snapshot", "snapshot": s.tracker.snapshot()}, default=_js))
        while True:
            await websocket.send_text(await q.get())
    except WebSocketDisconnect:
        pass
    finally:
        if q in s.subs: s.subs.remove(q)


# --------------------------------------------------------------- video analysis
MAX_VIDEO_BYTES = 1_000_000_000


@app.post("/vision/analyze")
async def vision_analyze(file: UploadFile = File(...), n_seats: int = Query(3, ge=1, le=7),
                         classifier: Literal["onnx", "template"] = "onnx", max_frames: int = Query(300_000, ge=1)):
    """Analyse a LOCAL video the user is authorised to analyse. The file never leaves this machine
    (the API only binds to localhost) and is deleted right after processing."""
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".mp4"); os.close(fd)
    size = 0
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > MAX_VIDEO_BYTES: raise HTTPException(413, "video too large")
                out.write(chunk)
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(POOL, lambda: _analyse_video(path, n_seats, classifier, max_frames))
    finally:
        try: os.remove(path)
        except OSError: pass


def _analyse_video(path: str, n_seats: int, kind: str, max_frames: int) -> dict:
    import cv2
    from vision.classify import default_classifier
    from vision.detect import detect
    from vision.track import CardTracker
    from vision.video import FrameGate
    clf = default_classifier(kind)
    cap = cv2.VideoCapture(path)
    if not cap.isOpened(): raise HTTPException(422, "cannot decode video")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    trk = None; gate = FrameGate(); last = []; lat = []; events = []; n = 0
    while n < max_frames:
        ok, fr = cap.read()
        if not ok: break
        n += 1
        t = time.perf_counter()
        if trk is None:
            h, w = fr.shape[:2]
            zones = [(0, 0, w, h * 0.35, -1)] + [(w / n_seats * i, h * 0.35, w / n_seats * (i + 1), h, i) for i in range(n_seats)]
            trk = CardTracker(min_conf=clf.min_conf, zones=zones)
        if gate.changed(fr) or not last:
            last = detect(fr, clf)
        for e in trk.update(last, ts=n / fps):
            events.append({"type": e.type.value, "round_id": e.round_id, "seat": e.seat, "slot": e.slot, "rank": e.rank,
                           "suit": e.suit, "confidence": e.confidence, "ts": e.ts, "provenance": "vision"})
        lat.append((time.perf_counter() - t) * 1000)
    cap.release()
    return {"schema_version": SCHEMA, "frames": n, "skipped": gate.skipped, "classifier": clf.name,
            "events": events, "cards": sum(e["type"] == "CARD" for e in events),
            "ms_per_frame_p50": float(np.percentile(lat, 50)) if lat else 0.0,
            "ms_per_frame_p95": float(np.percentile(lat, 95)) if lat else 0.0}
