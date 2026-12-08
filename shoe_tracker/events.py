"""Event-sourced journal (append-only, serialisable, replayable)."""
from __future__ import annotations
from dataclasses import dataclass, fields
from enum import Enum
import json
from types import MappingProxyType
from typing import Iterable

_EMPTY = MappingProxyType({})     # shared, read-only default payload: no dict allocated per event


class EType(str, Enum):
    SESSION_START = "SESSION_START"
    CARD = "CARD"                 # validated card event
    ROUND_START = "ROUND_START"
    ROUND_END = "ROUND_END"       # cards collected (NOT a shuffle)
    SIGNAL = "SIGNAL"             # shuffle-related evidence (payload.kind)
    SHUFFLE_START = "SHUFFLE_START"
    SHUFFLE_END = "SHUFFLE_END"
    NEW_SHOE = "NEW_SHOE"
    CANCEL_SHUFFLE = "CANCEL_SHUFFLE"
    UNDO_RESET = "UNDO_RESET"
    MARK_UNKNOWN = "MARK_UNKNOWN"
    SET_DEALT = "SET_DEALT"       # correct number of cards dealt before tracking
    CORRECT = "CORRECT"           # replace rank/suit of an earlier CARD event
    VOID = "VOID"                 # cancel an earlier CARD event
    RESUME = "RESUME"             # resume after TRACKING_INVALID


@dataclass(slots=True)
class Event:
    type: EType
    ts: float = 0.0                       # monotonic seconds
    id: int = -1                          # assigned by the journal
    shoe_id: str = ""                     # filled by the tracker
    round_id: int = 0
    seat: int = -1                        # -1 = dealer, 0.. seats
    slot: int = -1                        # card slot within the hand (dedup key)
    rank: int = -1
    suit: int = -1
    confidence: float = 1.0
    provenance: str = "manual"            # vision | simulator | manual | replay
    state_version: int = 0
    payload: object = _EMPTY              # mapping; never mutated after construction

    def to_json(self) -> str:
        d = {f.name: getattr(self, f.name) for f in fields(self)}
        d["type"] = self.type.value; d["payload"] = dict(self.payload)
        return json.dumps(d, separators=(",", ":"))

    @staticmethod
    def from_json(s: str) -> "Event":
        d = json.loads(s); d["type"] = EType(d["type"]); d["payload"] = d.get("payload") or _EMPTY; return Event(**d)


class Journal:
    def __init__(self, events: Iterable[Event] = ()):
        self.events: list[Event] = []
        self._next = 0                 # monotonic: ids stay unique after old events are compacted away
        for e in events:
            self.append(e)

    def append(self, e: Event) -> Event:
        e.id = self._next; self._next += 1
        self.events.append(e)
        return e

    def dumps(self) -> str:
        return "\n".join(e.to_json() for e in self.events)

    @staticmethod
    def loads(s: str) -> "Journal":
        j = Journal()
        for line in s.splitlines():
            if line.strip():
                e = Event.from_json(line); j.events.append(e); j._next = max(j._next, e.id + 1)
        return j
