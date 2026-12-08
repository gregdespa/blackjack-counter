"""How recognition errors propagate into the tracker: reliability levels, invalid shoes, composition error."""
from __future__ import annotations
import numpy as np
from rule_profiles.profile import RuleProfile
from simulator.game import Game, Bets, BasicPolicy
from shoe_tracker.tracker import ShoeTracker
from shoe_tracker.events import Event, EType


def tracker_error_study(rules: RuleProfile, rank_err: float, miss: float, rounds: int = 4000, seed: int = 0, n_seats: int = 3,
                        operator: str = "resume_unknown") -> dict:
    """operator: 'resume_unknown' = on INVALID quarantine the bad reading (RESUME + MARK_UNKNOWN) and confirm
    detected shuffles when cards are buffered; 'naive_new_shoe' = on INVALID declare a NEW SHOE (wrong in mid-shoe)
    and never confirm a pending shuffle (shows why recovery policy matters)."""
    g = Game(rules, seed=seed); pol = BasicPolicy(rules); rng = np.random.default_rng(seed + 1)
    tr = ShoeTracker(rules, fresh_start=True)
    levels = {"VALIDATED": 0, "ESTIMATED": 0, "DEGRADED": 0, "INDETERMINATE": 0, "INVALID": 0}
    shoes_invalid = 0; shoes_total = 0; comp_err = []; last_shoe = tr.shoe.shoe_id; shoe_had_invalid = False
    last_shoes_played = g.shoes_played
    for _ in range(rounds):
        before = g.shoes_played
        if g.need_shuffle():
            # visible shuffle: the same three signals the simulator/vision would emit
            for k in ("shuffle_animation", "tray_merge", "shoe_loaded"):
                tr.submit(Event(EType.SIGNAL, payload={"kind": k}, provenance="simulator"))
        o = g.play_round([Bets(1.0) for _ in range(n_seats)], pol)
        if g.shoes_played != last_shoes_played:
            # card events of the NEW shoe started this round: handled by tracker auto-confirm
            if shoe_had_invalid: shoes_invalid += 1
            shoes_total += 1; shoe_had_invalid = False; last_shoes_played = g.shoes_played
        for (rid, seat, slot, r, s) in o["events"]:
            if miss and rng.random() < miss: continue
            if rank_err and rng.random() < rank_err: r = int(rng.integers(13))
            tr.submit(Event(EType.CARD, round_id=rid, seat=seat, slot=slot, rank=r, suit=s, provenance="simulator"))
        tr.submit(Event(EType.ROUND_END, round_id=g.round_id, provenance="simulator"))
        lvl = tr.reliability().level.value; levels[lvl] += 1
        if lvl == "INVALID":
            shoe_had_invalid = True
            if operator == "resume_unknown":
                tr.submit(Event(EType.RESUME)); tr.submit(Event(EType.MARK_UNKNOWN, payload={"n": 1}))
            else:
                tr.submit(Event(EType.NEW_SHOE))
        elif operator == "resume_unknown" and tr.pending and tr.state.value == "SHOE_CHANGE_PENDING":
            tr.submit(Event(EType.SHUFFLE_END)); tr.submit(Event(EType.NEW_SHOE))   # the UI's "Confirm shuffle"
        # composition error vs truth
        truth = np.full((13, 4), rules.decks, dtype=np.int64)
        for c in g._shoe[:g._pos]: truth[c >> 2, c & 3] -= 1
        comp_err.append(int(np.abs(tr.shoe.comp.counts - truth).sum()))
    n = sum(levels.values())
    return {"operator": operator, "rank_error": rank_err, "miss_rate": miss, "rounds": rounds,
            "reliability_fraction": {k: v / n for k, v in levels.items()},
            "composition_abs_error_cards_mean": float(np.mean(comp_err)), "composition_abs_error_cards_p95": float(np.percentile(comp_err, 95)),
            "shoes": shoes_total, "shoes_that_hit_invalid": shoes_invalid}
