"""Independent reliability assessment (no dependency on the tracker)."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum


class Reliability(str, Enum):
    VALIDATED = "VALIDATED"
    ESTIMATED = "ESTIMATED"
    DEGRADED = "DEGRADED"
    INDETERMINATE = "INDETERMINATE"
    INVALID = "INVALID"


ORDER = [Reliability.VALIDATED, Reliability.ESTIMATED, Reliability.DEGRADED,
         Reliability.INDETERMINATE, Reliability.INVALID]


def worst(*levels: Reliability) -> Reliability:
    return max(levels, key=ORDER.index)


@dataclass
class Assessment:
    level: Reliability
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    def asdict(self):
        return {"level": self.level.value, "reasons": self.reasons, "flags": self.flags}


def assess_shoe(*, state: str, origin: str, observed: int, n_unknown: int,
                assumed_dealt_before: int | None, low_conf_cards: int,
                impossible: bool = False, stream_gap: bool = False,
                rules_known: bool = True, stale: bool = False,
                desync: bool = False, double_count_suspected: bool = False,
                total_cards: int = 416) -> Assessment:
    """Map tracking facts to a reliability level. A high vision-model confidence
    never upgrades the level: only a fully observed shoe can be VALIDATED."""
    reasons, flags = [], []
    lvl = Reliability.VALIDATED
    def down(l, why, flag=None):
        nonlocal lvl
        lvl = worst(lvl, l); reasons.append(why)
        if flag: flags.append(flag)
    if impossible or state == "TRACKING_INVALID":
        down(Reliability.INVALID, "impossible composition or tracking invalidated", "IMPOSSIBLE_CARD")
    if desync:
        down(Reliability.INVALID, "components out of sync", "DESYNC")
    if stale:
        down(Reliability.DEGRADED, "result computed on an outdated state", "STALE_RESULT")
    if state in ("SHOE_UNKNOWN",) or origin == "partial":
        if assumed_dealt_before is None:
            down(Reliability.INDETERMINATE, "session started mid-shoe: composition unknown", "MID_SHOE_START")
        else:
            down(Reliability.ESTIMATED, "mid-shoe start with user-estimated dealt count", "MID_SHOE_START")
    if state in ("SHUFFLE_SUSPECTED",):
        down(Reliability.ESTIMATED, "possible shuffle not confirmed", "SHOE_CHANGE_UNCONFIRMED")
    if state in ("SHUFFLE_IN_PROGRESS", "SHOE_CHANGE_PENDING"):
        down(Reliability.INDETERMINATE, "shuffle in progress: current composition about to be replaced", "SHOE_CHANGE_UNCONFIRMED")
    if n_unknown > 0:
        frac = n_unknown / max(total_cards, 1)
        if n_unknown <= 3 and frac < 0.01:
            down(Reliability.ESTIMATED, f"{n_unknown} unobserved dealt card(s)", "MISSED_CARD")
        else:
            down(Reliability.DEGRADED, f"{n_unknown} unobserved dealt cards ({frac:.1%} of shoe)", "MISSED_CARD")
    if low_conf_cards > 0:
        down(Reliability.ESTIMATED, f"{low_conf_cards} low-confidence card reading(s)", "UNCERTAIN_CARD")
    if double_count_suspected:
        down(Reliability.DEGRADED, "possible double count", "DOUBLE_COUNT")
    if stream_gap:
        down(Reliability.DEGRADED, "video stream interrupted", "STREAM_GAP")
    if not rules_known:
        down(Reliability.DEGRADED, "rules unknown", "RULES_UNKNOWN")
    if lvl == Reliability.VALIDATED and observed == 0:
        reasons.append("fresh shoe, nothing observed yet")
    return Assessment(lvl, reasons, flags)
