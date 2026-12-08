"""Shoe tracker: event-sourced composition + shoe-change state machine."""
from __future__ import annotations
import copy, uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
import numpy as np
from rule_profiles.profile import RuleProfile
from uncertainty_engine.assess import assess_shoe
from .composition import Composition, ImpossibleComposition
from .events import Event, EType, Journal
from . import counting


class ShoeState(str, Enum):
    SHOE_UNKNOWN = "SHOE_UNKNOWN"
    SHOE_INITIALIZING = "SHOE_INITIALIZING"
    SHOE_ACTIVE = "SHOE_ACTIVE"
    CUT_CARD_APPROACHING = "CUT_CARD_APPROACHING"
    SHUFFLE_SUSPECTED = "SHUFFLE_SUSPECTED"
    SHUFFLE_IN_PROGRESS = "SHUFFLE_IN_PROGRESS"
    SHOE_CHANGE_PENDING = "SHOE_CHANGE_PENDING"
    NEW_SHOE_CONFIRMED = "NEW_SHOE_CONFIRMED"
    TRACKING_INVALID = "TRACKING_INVALID"


# evidence of a shuffle. 'dealer_change' and 'round_collect' are deliberately
# NOT shuffle evidence (spec: a dealer change / end-of-round collection is not
# a new shoe); they are journaled and ignored.
SHUFFLE_KINDS = {"shuffle_animation", "tray_merge", "long_pause", "shoe_loaded", "manual"}
IGNORED_KINDS = {"dealer_change", "round_collect"}


@dataclass
class ShoeRecord:
    shoe_id: str
    comp: Composition
    origin: str                      # 'full' | 'partial'
    cards: list = field(default_factory=list)        # applied CARD event ids
    slots: dict = field(default_factory=dict)        # (round,seat,slot)->event id
    unknown: int = 0
    assumed_dealt_before: int | None = None
    low_conf: int = 0
    cut_seen: bool = False
    started_ts: float = 0.0
    auto_unknown: int = 0                            # cards inferred as missed by the round-structure audit
    audited: set = field(default_factory=set)
    seq: int = 0
    last_state: str = ""                             # tracker state right after this shoe's last card

    @property
    def observed(self): return len(self.cards)

    @property
    def dealt_estimate(self):
        return self.observed + self.unknown + (self.assumed_dealt_before or 0)


class ShoeTracker:
    def __init__(self, rules: RuleProfile | None = None, *, journal: Journal | None = None,
                 cut_margin: float = 0.04, min_auto_pen: float = 0.25,
                 suspect_timeout: float = 30.0, min_confidence: float = 0.9,
                 fresh_start: bool = False, session_id: str | None = None):
        self.session_id = session_id or uuid.uuid4().hex[:6]
        self.rules = rules or RuleProfile()
        self.params = dict(cut_margin=cut_margin, min_auto_pen=min_auto_pen,
                           suspect_timeout=suspect_timeout, min_confidence=min_confidence,
                           fresh_start=fresh_start, session_id=self.session_id)
        self.journal = journal or Journal()
        self.fresh_start = fresh_start
        self.warnings: deque[str] = deque(maxlen=50)     # bounded: a long session must not grow memory
        self.version = 0
        self.archive: list[ShoeRecord] = []
        self._base_record: ShoeRecord | None = None   # set by compact(): the anchor shoe a rebuild restarts from
        self._reset_state()

    # ------------------------------------------------------------ plumbing
    def _reset_state(self):
        d = self.rules.decks
        if self.fresh_start:
            self.state = ShoeState.SHOE_INITIALIZING
            origin = "full"
        else:
            self.state = ShoeState.SHOE_UNKNOWN
            origin = "partial"
        if self._base_record is not None:
            self.shoe = copy.deepcopy(self._base_record)
            self._seq = self.shoe.seq
            self.state = ShoeState(self.shoe.last_state or "SHOE_ACTIVE")
        else:
            self._seq = 0
            self.shoe = ShoeRecord(f"{self.session_id}-S{self._seq:03d}", Composition.fresh(d), origin, seq=self._seq)
        self.prev_state = self.state
        self.signals: dict[str, float] = {}
        self.pending: list[Event] = []
        self.impossible = False
        self.double_count = 0
        self.stream_gap = False
        self._void: set[int] = set(); self._corr: dict[int, tuple[int, int]] = {}
        self._resets: list[tuple[ShoeRecord, int]] = []   # (archived shoe, journal id of reset)
        self._cbi: dict[int, tuple[int, int]] = {}

    def _bump(self):
        self.version += 1

    # ------------------------------------------------------------ public
    def submit(self, ev: Event) -> dict:
        """Append to the journal then apply. Returns {'applied': bool, ...}."""
        ev.state_version = self.version
        ev.shoe_id = self.shoe.shoe_id
        self.journal.append(ev)
        if ev.type in (EType.CORRECT, EType.VOID, EType.RESUME, EType.UNDO_RESET) and not getattr(self, "_replaying", False):
            self.rebuild()
            return {"applied": True, "rebuilt": True, "version": self.version}
        return self._apply(ev)

    def rebuild(self) -> None:
        """Recompute the whole state from the journal (used after corrections)."""
        fresh = ShoeTracker(self.rules, journal=Journal(), **self.params)
        fresh._base_record = self._base_record
        fresh._reset_state()
        fresh._replaying = True
        events = self.journal.events
        for e in events:
            if e.type == EType.VOID: fresh._void.add(e.payload["target"])
            elif e.type == EType.CORRECT: fresh._corr[e.payload["target"]] = (e.payload["rank"], e.payload["suit"])
        for e in events:
            fresh._apply(e)
        for k in ("state", "prev_state", "shoe", "signals", "pending", "impossible",
                  "double_count", "stream_gap", "archive", "_resets", "_void", "_corr", "warnings", "_cbi", "_seq"):
            setattr(self, k, getattr(fresh, k))
        self.version += 1

    # -------------------------------------------------------- application
    def _apply(self, e: Event) -> dict:
        t = e.type
        if t == EType.CARD:
            return self._on_card(e)
        if t == EType.SIGNAL:
            return self._on_signal(e.payload.get("kind", ""), e.ts)
        if t == EType.SHUFFLE_START:
            self._begin_shuffle(e.ts, manual=True); return {"applied": True}
        if t == EType.SHUFFLE_END:
            if self.state in (ShoeState.SHUFFLE_IN_PROGRESS, ShoeState.SHUFFLE_SUSPECTED):
                self.signals["manual"] = e.ts
                self.state = ShoeState.SHOE_CHANGE_PENDING; self._bump()
            return {"applied": True}
        if t == EType.CANCEL_SHUFFLE:
            self._cancel_shuffle(); return {"applied": True}
        if t == EType.NEW_SHOE:
            self._new_shoe(e.ts, auto=False); return {"applied": True}
        if t == EType.MARK_UNKNOWN:
            self.shoe.unknown += int(e.payload.get("n", 1)); self._bump(); return {"applied": True}
        if t == EType.SET_DEALT:
            self.shoe.assumed_dealt_before = max(int(e.payload["n"]), 0); self._bump(); return {"applied": True}
        if t == EType.ROUND_END:
            return self._audit_round(e.round_id)
        if t == EType.SESSION_START:
            return {"applied": True}
        if t == EType.RESUME:
            if self.state == ShoeState.TRACKING_INVALID and not self.shoe.comp.validate():
                self.impossible = False
                self.state = ShoeState.SHOE_UNKNOWN if self.shoe.origin == "partial" else ShoeState.SHOE_ACTIVE
                self._bump()
            return {"applied": True}
        if t == EType.UNDO_RESET:
            return self._undo_reset()
        return {"applied": False}   # CORRECT/VOID handled via pre-scan; ROUND_* informational

    def _pen_state(self):
        pen = self.shoe.dealt_estimate / self.shoe.comp.total_cards
        if pen >= self.rules.penetration - self.params["cut_margin"] or self.shoe.cut_seen:
            return ShoeState.CUT_CARD_APPROACHING
        return ShoeState.SHOE_ACTIVE

    def _on_card(self, e: Event) -> dict:
        if e.id in self._void:
            return {"applied": False, "voided": True}
        if e.id in self._corr:
            e = copy.copy(e); e.rank, e.suit = self._corr[e.id]
        if self.state == ShoeState.TRACKING_INVALID:
            self.warnings.append("card ignored: tracking invalid"); return {"applied": False}
        st = self.state
        if st == ShoeState.SHUFFLE_SUSPECTED:        # false alarm: cards keep coming
            self._cancel_shuffle()
        elif st in (ShoeState.SHUFFLE_IN_PROGRESS, ShoeState.SHOE_CHANGE_PENDING):
            if self._auto_confirm_ok():
                self._new_shoe(e.ts, auto=True)
            else:
                self.pending.append(e)       # held until manual confirm / cancel
                return {"applied": False, "buffered": True}
        return self._count(e)

    def _count(self, e: Event) -> dict:
        sh = self.shoe
        key = (e.round_id, e.seat, e.slot)
        if e.slot >= 0 and key in sh.slots:
            self.double_count += 1
            same = self._same_card(sh.slots[key], e)
            if not same:
                self.warnings.append(f"conflicting reading for slot {key}; use CORRECT")
            return {"applied": False, "duplicate": True}
        try:
            sh.comp.remove(e.rank, e.suit)
        except ImpossibleComposition as ex:
            self.impossible = True; self.state = ShoeState.TRACKING_INVALID
            self.warnings.append(str(ex)); self._bump()
            return {"applied": False, "invalid": True}
        sh.cards.append(e.id)
        self._cbi[e.id] = (e.rank, e.suit)
        if e.slot >= 0: sh.slots[key] = e.id
        if e.confidence < self.params["min_confidence"]: sh.low_conf += 1
        if self.state in (ShoeState.NEW_SHOE_CONFIRMED, ShoeState.SHOE_INITIALIZING):
            self.state = ShoeState.SHOE_ACTIVE
        if self.state in (ShoeState.SHOE_ACTIVE, ShoeState.CUT_CARD_APPROACHING):
            self.state = self._pen_state()
        sh.last_state = self.state.value
        self._bump()
        return {"applied": True, "version": self.version}

    def _same_card(self, prev_id, e):
        return self._cbi.get(prev_id) == (e.rank, e.suit)

    def _audit_round(self, round_id: int) -> dict:
        """Infer silently missed cards from the structure of a finished round.

        A dealt hand always has >= 2 cards, slot indices are consecutive, and the dealer's hole card is dealt (even if
        never turned over).  Every missing card is a dealt-but-unobserved card => counted as UNKNOWN, which lowers
        the reliability level instead of silently claiming VALIDATED."""
        sh = self.shoe
        if round_id in sh.audited or self.state in (ShoeState.TRACKING_INVALID,):
            return {"applied": False}
        sh.audited.add(round_id)
        by_seat: dict[int, list[int]] = {}
        for (rid, seat, slot) in sh.slots:
            if rid == round_id: by_seat.setdefault(seat, []).append(slot)
        missing = 0
        for seat, slots in by_seat.items():
            n, span = len(slots), max(slots) + 1
            missing += max(span - n, 0)
            if span == 1: missing += 1               # a lone card: its partner was never seen
        if missing:
            sh.unknown += missing; sh.auto_unknown += missing
            self.warnings.append(f"round {round_id}: {missing} dealt card(s) never observed (marked unknown)")
            self._bump()
        return {"applied": True, "missing": missing}

    # ------------------------------------------------------------ shuffles
    def _auto_confirm_ok(self) -> bool:
        distinct = {k for k in self.signals if k in SHUFFLE_KINDS}
        pen = self.shoe.dealt_estimate / self.shoe.comp.total_cards
        return len(distinct) >= 2 and (pen >= self.params["min_auto_pen"] or self.shoe.cut_seen)

    def _begin_shuffle(self, ts, manual=False):
        if self.state in (ShoeState.SHOE_ACTIVE, ShoeState.CUT_CARD_APPROACHING, ShoeState.SHUFFLE_SUSPECTED,
                          ShoeState.SHOE_UNKNOWN, ShoeState.SHOE_INITIALIZING, ShoeState.NEW_SHOE_CONFIRMED):
            if self.state not in (ShoeState.SHUFFLE_SUSPECTED,):
                self.prev_state = self.state
            self.signals["manual" if manual else "shuffle_animation"] = ts
            self.state = ShoeState.SHUFFLE_IN_PROGRESS; self._bump()

    def _on_signal(self, kind: str, ts: float) -> dict:
        if kind in IGNORED_KINDS or kind == "":
            return {"applied": False, "ignored": kind}
        if self.state == ShoeState.TRACKING_INVALID:
            return {"applied": False}
        if kind == "cut_card_seen":
            self.shoe.cut_seen = True
            if self.state == ShoeState.SHOE_ACTIVE: self.state = ShoeState.CUT_CARD_APPROACHING
            self._bump(); return {"applied": True}
        if kind not in SHUFFLE_KINDS:
            return {"applied": False, "ignored": kind}
        if self.state == ShoeState.SHUFFLE_SUSPECTED and self.signals:
            if ts - min(self.signals.values()) > self.params["suspect_timeout"]:
                self._cancel_shuffle()          # stale suspicion expires
        if self.state in (ShoeState.SHOE_ACTIVE, ShoeState.CUT_CARD_APPROACHING,
                          ShoeState.SHOE_UNKNOWN, ShoeState.SHOE_INITIALIZING):
            self.prev_state = self.state
            self.signals = {kind: ts}
            self.state = ShoeState.SHUFFLE_SUSPECTED; self._bump()
        elif self.state == ShoeState.SHUFFLE_SUSPECTED:
            self.signals[kind] = ts
            if len({k for k in self.signals if k in SHUFFLE_KINDS}) >= 2:
                self.state = ShoeState.SHUFFLE_IN_PROGRESS
            self._bump()
        elif self.state == ShoeState.SHUFFLE_IN_PROGRESS:
            self.signals[kind] = ts
            if kind == "shoe_loaded":
                self.state = ShoeState.SHOE_CHANGE_PENDING
            self._bump()
        return {"applied": True, "state": self.state.value}

    def _cancel_shuffle(self):
        if self.state in (ShoeState.SHUFFLE_SUSPECTED, ShoeState.SHUFFLE_IN_PROGRESS, ShoeState.SHOE_CHANGE_PENDING):
            self.state = self.prev_state
            self.signals = {}
            pend, self.pending = self.pending, []
            for p in pend:
                self._count(p)
            self._bump()

    def _new_shoe(self, ts, auto: bool):
        old = self.shoe
        self.archive.append(old)
        self._resets.append((old, len(self.journal.events) - 1))
        self._seq += 1
        self.shoe = ShoeRecord(f"{self.session_id}-S{self._seq:03d}", Composition.fresh(self.rules.decks), "full", started_ts=ts, seq=self._seq)
        self.state = ShoeState.NEW_SHOE_CONFIRMED
        self.signals = {}; self.impossible = False; self.double_count = 0
        pend, self.pending = self.pending, []
        self.version += 1
        for p in pend:
            self._count(p)

    def _undo_reset(self) -> dict:
        if not self._resets:
            self.warnings.append("nothing to undo"); return {"applied": False}
        old, _ = self._resets.pop()
        self.archive.remove(old)
        cur = self.shoe
        self.shoe = old
        self.state = self._pen_state() if old.cards else self.prev_state
        for cid in list(cur.cards):                     # cards dealt since the reset
            rk, su = self._cbi[cid]
            try: self.shoe.comp.remove(rk, su); self.shoe.cards.append(cid)
            except ImpossibleComposition:
                self.impossible = True; self.state = ShoeState.TRACKING_INVALID
        self._bump(); return {"applied": True}

    def compact(self, keep_shoes: int = 2, sink=None) -> int:
        """Bound memory in very long sessions.

        Keeps the current shoe, the last `keep_shoes - 1` archived shoes and ONE extra archived shoe, the *anchor*,
        whose final state is the base from which a rebuild restarts.  Everything older (journal events, per-card
        references, shoe records) is dropped after being handed to `sink(list[Event])` (e.g. persisted to SQLite).
        Rebuilding from the trimmed journal then reproduces exactly the same state (tested).  Returns #events dropped."""
        keep_archived = max(keep_shoes - 1, 0)
        if len(self.archive) <= keep_archived + 1:
            return 0
        drop = len(self.archive) - (keep_archived + 1)
        anchor = self.archive[drop]
        cut = (max(anchor.cards) + 1) if anchor.cards else 0
        removed = [e for e in self.journal.events if e.id < cut]
        if sink and removed:
            sink(removed)
        self.journal.events = [e for e in self.journal.events if e.id >= cut]
        for rec in self.archive[:drop]:
            for cid in rec.cards:
                self._cbi.pop(cid, None)
        self.archive = self.archive[drop:]
        self._resets = [(rec, i) for rec, i in self._resets if any(rec is a for a in self.archive)]
        self._base_record = copy.deepcopy(anchor)
        return len(removed)

    # ------------------------------------------------------------ outputs
    def reliability(self):
        sh = self.shoe
        return assess_shoe(state=self.state.value, origin=sh.origin, observed=sh.observed,
                           n_unknown=sh.unknown, assumed_dealt_before=sh.assumed_dealt_before,
                           low_conf_cards=sh.low_conf, impossible=self.impossible,
                           double_count_suspected=self.double_count > 0,
                           stream_gap=self.stream_gap, total_cards=sh.comp.total_cards)

    def estimated_counts(self) -> np.ndarray:
        """Float expectation of the unseen composition, spreading unobserved
        dealt cards proportionally (mid-shoe start / missed / burnt cards)."""
        sh = self.shoe
        c = sh.comp.counts.astype(np.float64)
        k = sh.unknown + (sh.assumed_dealt_before or 0)
        n = c.sum()
        return c * max(1.0 - k / n, 0.0) if n > 0 and k > 0 else c

    def snapshot(self) -> dict:
        sh = self.shoe; comp = sh.comp
        rel = self.reliability()
        n_unk = sh.unknown + (sh.assumed_dealt_before or 0)
        return {
            "shoe_id": sh.shoe_id, "version": self.version, "state": self.state.value,
            "origin": sh.origin, "reliability": rel.asdict(),
            "observed": sh.observed, "unknown_dealt": sh.unknown, "auto_unknown": sh.auto_unknown,
            "assumed_dealt_before": sh.assumed_dealt_before,
            "dealt_estimate": sh.dealt_estimate,
            "remaining_estimate": comp.total_cards - sh.dealt_estimate,
            "decks_remaining": (comp.total_cards - sh.dealt_estimate) / 52.0,
            "penetration": sh.dealt_estimate / comp.total_cards,
            "cut_hint_cards": self.rules.cut_hint_cards,
            "composition": comp.counts.tolist(), "stats": comp.stats(),
            "counts": counting.all_systems(comp.counts, comp.decks, n_unk),
            "pending_cards": len(self.pending), "warnings": list(self.warnings)[-5:],
            "archived_shoes": len(self.archive),
        }
