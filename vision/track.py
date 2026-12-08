"""Temporal validation + de-duplication: one CARD event per physical card, however many frames it is visible."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from shoe_tracker.events import Event, EType


@dataclass
class Track:
    id: int
    center: np.ndarray
    log_rank: np.ndarray = field(default_factory=lambda: np.zeros(13))
    log_suit: np.ndarray = field(default_factory=lambda: np.zeros(4))
    frames: int = 0
    streak: int = 0
    missed: int = 0
    confirmed: bool = False
    emitted: bool = False
    seat: int = -1
    slot: int = -1
    conf_sum: float = 0.0
    last_label: tuple = (-1, -1)

    def label(self):
        return int(self.log_rank.argmax()), int(self.log_suit.argmax())


class CardTracker:
    """Frame-by-frame association (nearest-centre with gating), vote-based confirmation,
    occlusion tolerance (`max_gap` frames) and round segmentation."""

    def __init__(self, zones=None, confirm_frames=3, min_conf=0.55, max_gap=45, gate_frac=0.6,
                 collect_gap=20, face_down_ok=True):
        self.zones = zones or []                  # list of (x0,y0,x1,y1,seat)
        self.confirm_frames, self.min_conf, self.max_gap = confirm_frames, min_conf, max_gap
        self.gate_frac, self.collect_gap = gate_frac, collect_gap
        self.tracks: list[Track] = []
        self._next = 0; self.round_id = 1
        self._slots: dict = {}
        self._empty_frames = 0; self._had_cards = False
        self.frame_idx = 0

    def _seat_of(self, c):
        for (x0, y0, x1, y1, seat) in self.zones:
            if x0 <= c[0] < x1 and y0 <= c[1] < y1: return seat
        return 0

    def update(self, dets, ts: float = 0.0) -> list[Event]:
        self.frame_idx += 1
        events: list[Event] = []
        dets = [d for d in dets if d.face_up]
        used = set()
        # greedy nearest association
        pairs = []
        for ti, t in enumerate(self.tracks):
            for di, d in enumerate(dets):
                dist = float(np.hypot(*(t.center - np.array(d.center))))
                if dist < self.gate_frac * d.size: pairs.append((dist, ti, di))
        pairs.sort()
        assigned_t = set()
        for dist, ti, di in pairs:
            if ti in assigned_t or di in used: continue
            assigned_t.add(ti); used.add(di)
            t, d = self.tracks[ti], dets[di]
            t.center = np.array(d.center); t.frames += 1; t.missed = 0
            t.log_rank += np.log(np.clip(d.rank_p, 1e-4, 1)); t.log_suit += np.log(np.clip(d.suit_p, 1e-4, 1))
            t.conf_sum += d.card_conf
            lab = (int(d.rank_p.argmax()), int(d.suit_p.argmax()))
            t.streak = t.streak + 1 if (lab == t.label() and d.card_conf >= self.min_conf) else 0
        new_ids = set()
        for di, d in enumerate(dets):
            if di in used: continue
            t = Track(self._next, np.array(d.center)); self._next += 1
            t.log_rank += np.log(np.clip(d.rank_p, 1e-4, 1)); t.log_suit += np.log(np.clip(d.suit_p, 1e-4, 1))
            t.frames = 1; t.conf_sum = d.card_conf
            t.streak = 1 if d.card_conf >= self.min_conf else 0
            t.seat = self._seat_of(t.center)
            self.tracks.append(t); new_ids.add(t.id)
        matched_ids = {self.tracks[i].id for i in assigned_t}
        for t in self.tracks:                         # occlusion bookkeeping
            if t.id not in matched_ids and t.id not in new_ids: t.missed += 1
        # confirmation -> exactly one CARD event per track
        for t in self.tracks:
            if not t.emitted and t.streak >= self.confirm_frames:
                r, s = t.label()
                key = (self.round_id, t.seat)
                t.slot = self._slots.get(key, 0); self._slots[key] = t.slot + 1
                t.confirmed = t.emitted = True; self._had_cards = True
                avg = t.conf_sum / max(t.frames, 1)
                events.append(Event(EType.CARD, ts=ts, round_id=self.round_id, seat=t.seat, slot=t.slot,
                                    rank=r, suit=s, confidence=float(avg), provenance="vision",
                                    payload={"track": t.id}))
        # drop lost tracks (occlusion tolerance first)
        self.tracks = [t for t in self.tracks if t.missed <= self.max_gap]
        live_confirmed = [t for t in self.tracks if t.confirmed and t.missed <= self.max_gap]
        visible = [t for t in self.tracks if t.missed == 0]
        # round segmentation: table empty for collect_gap frames after having cards => cards collected
        if not visible:
            self._empty_frames += 1
            if self._had_cards and self._empty_frames >= self.collect_gap:
                events.append(Event(EType.ROUND_END, ts=ts, round_id=self.round_id, provenance="vision"))
                self.round_id += 1; self._had_cards = False; self.tracks = []
        else:
            self._empty_frames = 0
        return events
