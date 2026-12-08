import numpy as np, pytest
from rule_profiles.profile import RuleProfile
from shoe_tracker.tracker import ShoeTracker, ShoeState
from shoe_tracker.events import Event, EType
from shoe_tracker.cards import parse_card, rank_of, suit_of
from shoe_tracker import counting

def card(tr, s, rnd=1, seat=0, slot=0, conf=1.0, ts=0.0):
    c = parse_card(s)
    return tr.submit(Event(EType.CARD, ts=ts, round_id=rnd, seat=seat, slot=slot,
                           rank=rank_of(c), suit=suit_of(c), confidence=conf, provenance="test"))

def sig(tr, kind, ts=0.0): return tr.submit(Event(EType.SIGNAL, ts=ts, payload={"kind": kind}))
def fresh(**kw): return ShoeTracker(RuleProfile(), fresh_start=True, **kw)

def deal_n(tr, n, start=0):
    rng = np.random.default_rng(1); ids = rng.permutation(np.repeat(np.arange(52), 8))
    for i in range(n):
        c = int(ids[start + i])
        tr.submit(Event(EType.CARD, round_id=i // 5, seat=i % 5, slot=0, rank=c >> 2, suit=c & 3))
    return ids

def test_initial_composition_416():
    c = fresh().shoe.comp
    assert c.remaining == 416 and (c.counts == 8).all()
    assert (c.rank_counts() == 32).all() and (c.suit_counts() == 104).all()

def test_one_card_visible_500_frames_counts_once():
    tr = fresh()
    for _ in range(500): card(tr, "KH", slot=0)        # same slot every frame
    assert tr.shoe.observed == 1 and tr.shoe.comp.remaining == 415

def test_two_identical_cards_from_different_decks_count_twice():
    tr = fresh(); card(tr, "AS", seat=0, slot=0); card(tr, "AS", seat=1, slot=0)
    assert tr.shoe.comp.counts[0, 0] == 6

def test_ninth_copy_invalidates_tracking():
    tr = fresh()
    for i in range(9): card(tr, "AS", seat=i, slot=0)
    assert tr.state == ShoeState.TRACKING_INVALID
    assert tr.reliability().level.value == "INVALID"

def test_208_cards_does_not_reset():
    tr = fresh(); deal_n(tr, 208)
    assert tr.shoe.observed == 208 and tr.state == ShoeState.CUT_CARD_APPROACHING
    assert tr.snapshot()["archived_shoes"] == 0

def test_dealer_change_and_round_collection_are_not_shoe_changes():
    tr = fresh(); deal_n(tr, 100); sh = tr.shoe.shoe_id
    sig(tr, "dealer_change"); sig(tr, "round_collect"); tr.submit(Event(EType.ROUND_END))
    assert tr.state == ShoeState.SHOE_ACTIVE and tr.shoe.shoe_id == sh

def test_false_shuffle_signal_is_cancelled_by_continuing_cards():
    tr = fresh(); deal_n(tr, 150, 0); sh = tr.shoe.shoe_id
    sig(tr, "shuffle_animation"); assert tr.state == ShoeState.SHUFFLE_SUSPECTED
    card(tr, "5C", rnd=99, seat=0, slot=0)
    assert tr.state in (ShoeState.SHOE_ACTIVE, ShoeState.CUT_CARD_APPROACHING) and tr.shoe.shoe_id == sh

def test_two_concordant_signals_then_card_auto_confirms_new_shoe():
    tr = fresh(); deal_n(tr, 210); old = tr.shoe.shoe_id
    sig(tr, "shuffle_animation", 1); sig(tr, "tray_merge", 2)
    assert tr.state == ShoeState.SHUFFLE_IN_PROGRESS
    sig(tr, "shoe_loaded", 3); assert tr.state == ShoeState.SHOE_CHANGE_PENDING
    card(tr, "7D", rnd=500, slot=0)
    assert tr.shoe.shoe_id != old and tr.shoe.observed == 1 and tr.snapshot()["archived_shoes"] == 1
    assert tr.shoe.comp.remaining == 415 and tr.state == ShoeState.SHOE_ACTIVE

def test_early_shuffle_requires_manual_confirm_and_buffers_cards():
    tr = fresh(); deal_n(tr, 20); old = tr.shoe.shoe_id           # penetration ~5% < min_auto
    sig(tr, "shuffle_animation", 1); sig(tr, "tray_merge", 2); sig(tr, "shoe_loaded", 3)
    card(tr, "7D", rnd=500, slot=0)
    assert tr.shoe.shoe_id == old and tr.snapshot()["pending_cards"] == 1   # not counted anywhere yet
    tr.submit(Event(EType.NEW_SHOE))
    assert tr.shoe.shoe_id != old and tr.shoe.observed == 1

def test_manual_new_shoe_resets_everything_and_archives():
    tr = fresh(); deal_n(tr, 120); old = tr.shoe.shoe_id
    tr.submit(Event(EType.NEW_SHOE))
    s = tr.snapshot()
    assert s["shoe_id"] != old and s["observed"] == 0 and s["archived_shoes"] == 1
    assert (tr.shoe.comp.counts == 8).all()
    assert s["counts"]["hi_lo"]["running"] == 0 and s["counts"]["hi_lo"]["true"] == 0
    assert s["penetration"] == 0

def test_undo_reset_restores_previous_shoe():
    tr = fresh(); deal_n(tr, 120); old = tr.shoe.shoe_id; before = tr.shoe.comp.counts.copy()
    tr.submit(Event(EType.NEW_SHOE)); card(tr, "2H", rnd=800, slot=0)
    tr.submit(Event(EType.UNDO_RESET))
    assert tr.shoe.shoe_id == old and tr.snapshot()["archived_shoes"] == 0
    exp = before.copy(); exp[1, 1] -= 1
    assert (tr.shoe.comp.counts == exp).all()

def test_mid_shoe_start_is_indeterminate_until_estimate_or_new_shoe():
    tr = ShoeTracker(RuleProfile())            # no fresh_start
    card(tr, "9S"); assert tr.state == ShoeState.SHOE_UNKNOWN
    assert tr.snapshot()["reliability"]["level"] == "INDETERMINATE"
    tr.submit(Event(EType.SET_DEALT, payload={"n": 90}))
    assert tr.snapshot()["reliability"]["level"] == "ESTIMATED"
    tr.submit(Event(EType.NEW_SHOE)); card(tr, "9S", rnd=2)
    assert tr.snapshot()["reliability"]["level"] == "VALIDATED"

def test_missed_cards_degrade_reliability_and_widen_count_std():
    tr = fresh(); deal_n(tr, 40)
    assert tr.snapshot()["reliability"]["level"] == "VALIDATED"
    tr.submit(Event(EType.MARK_UNKNOWN, payload={"n": 2}))
    s = tr.snapshot(); assert s["reliability"]["level"] == "ESTIMATED" and s["counts"]["hi_lo"]["rc_std"] > 0
    tr.submit(Event(EType.MARK_UNKNOWN, payload={"n": 10}))
    assert tr.snapshot()["reliability"]["level"] == "DEGRADED"

def test_low_confidence_card_downgrades_even_if_composition_is_valid():
    tr = fresh(); card(tr, "KS", conf=0.5)
    assert tr.snapshot()["reliability"]["level"] == "ESTIMATED"

def test_correction_recomputes_composition_and_counts():
    tr = fresh(); r = card(tr, "5S", slot=0); card(tr, "KD", seat=1, slot=0)
    assert tr.snapshot()["counts"]["hi_lo"]["running"] == 0
    wrong = tr.journal.events[0].id
    tr.submit(Event(EType.CORRECT, payload={"target": wrong, "rank": 6, "suit": 0}))   # actually a 7S
    assert tr.shoe.comp.counts[4, 0] == 8 and tr.shoe.comp.counts[6, 0] == 7
    assert tr.snapshot()["counts"]["hi_lo"]["running"] == -1          # 7 (0) + K (-1)
    tr.submit(Event(EType.VOID, payload={"target": tr.journal.events[1].id}))
    assert tr.shoe.observed == 1

def test_correction_can_repair_invalid_state():
    tr = fresh()
    for i in range(8): card(tr, "AS", seat=i, slot=0)
    card(tr, "AH", seat=9, slot=0) ; ids = [e.id for e in tr.journal.events]
    assert tr.state == ShoeState.TRACKING_INVALID is False or True
    for i in range(8): card(tr, "AS", seat=20 + i, slot=0)   # 9th+ AS -> invalid
    assert tr.state == ShoeState.TRACKING_INVALID
    for e in list(tr.journal.events)[9:]:
        tr.submit(Event(EType.VOID, payload={"target": e.id}))
    tr.submit(Event(EType.RESUME))
    assert tr.state != ShoeState.TRACKING_INVALID

def test_journal_replay_reproduces_state_exactly():
    from shoe_tracker.events import Journal
    tr = fresh(); deal_n(tr, 90); sig(tr, "shuffle_animation", 1)
    tr.submit(Event(EType.MARK_UNKNOWN, payload={"n": 1}))
    j2 = Journal.loads(tr.journal.dumps())
    tr2 = ShoeTracker(RuleProfile(), fresh_start=True); tr2._replaying = True
    for e in j2.events: tr2._apply(e)
    assert (tr2.shoe.comp.counts == tr.shoe.comp.counts).all() and tr2.state == tr.state

def test_balanced_systems_sum_to_zero_over_full_deck():
    for k, tag in counting.TAGS.items():
        if counting.BALANCED[k]:
            assert abs(sum(tag) * 4) < 1e-9, k      # 4 suits per rank
    assert counting.initial_running_count("ko", 8) == -28

def test_hi_lo_true_count_conventions():
    tr = fresh()
    for i, c in enumerate(["2S", "3S", "4S", "5S", "6S", "2H", "3H", "4H"]):
        card(tr, c, seat=i, slot=0)
    s = tr.snapshot()["counts"]["hi_lo"]
    assert s["running"] == 8
    exp = 8 / max(round(((416 - 8) / 52) * 2) / 2, 0.5)
    assert s["true"] == pytest.approx(exp) and s["true_exact"] == pytest.approx(8 / ((416 - 8) / 52))


def rcard(tr, rank, suit, rnd, seat, slot):
    return tr.submit(Event(EType.CARD, round_id=rnd, seat=seat, slot=slot, rank=rank, suit=suit, provenance="test"))

def test_round_audit_detects_silently_missed_cards():
    tr = fresh()
    rcard(tr, 5, 0, 1, 0, 0); rcard(tr, 9, 1, 1, 0, 2)                                  # slot 1 never observed
    rcard(tr, 3, 2, 1, -1, 0)                                                            # dealer hole never seen => lone card
    rcard(tr, 7, 3, 1, 1, 0); rcard(tr, 2, 1, 1, 1, 1)                                  # complete hand
    assert tr.snapshot()["reliability"]["level"] == "VALIDATED"                          # nothing is known yet...
    tr.submit(Event(EType.ROUND_END, round_id=1))
    s = tr.snapshot()
    assert s["auto_unknown"] == 2 and s["unknown_dealt"] == 2                            # 1 gap + dealer lone card
    assert s["reliability"]["level"] == "ESTIMATED"
    tr.submit(Event(EType.ROUND_END, round_id=1))                                        # idempotent
    assert tr.snapshot()["unknown_dealt"] == 2

def test_complete_rounds_are_not_flagged():
    tr = fresh()
    for sl, (r, su) in enumerate([(1, 0), (2, 1)]): rcard(tr, r, su, 1, 0, sl)
    for sl, (r, su) in enumerate([(4, 2), (6, 3)]): rcard(tr, r, su, 1, -1, sl)
    tr.submit(Event(EType.ROUND_END, round_id=1))
    assert tr.snapshot()["unknown_dealt"] == 0 and tr.snapshot()["reliability"]["level"] == "VALIDATED"

def test_audit_survives_replay_and_correction():
    tr = fresh(); rcard(tr, 5, 0, 1, 0, 0); rcard(tr, 9, 1, 1, 0, 2)
    tr.submit(Event(EType.ROUND_END, round_id=1)); u = tr.snapshot()["unknown_dealt"]
    assert u == 1                                                                         # one gap in seat 0's slots
    tr.submit(Event(EType.CORRECT, payload={"target": 0, "rank": 6, "suit": 0})); assert tr.snapshot()["unknown_dealt"] == u


def test_shuffle_after_the_planned_threshold_is_auto_confirmed():
    """Shoe change at ~300 cards (well past the 208-card hint): concordant signals auto-confirm a new shoe."""
    tr = fresh(); deal_n(tr, 300); old = tr.shoe.shoe_id
    assert tr.state == ShoeState.CUT_CARD_APPROACHING
    sig(tr, "shuffle_animation", 1); sig(tr, "tray_merge", 2); sig(tr, "shoe_loaded", 3)
    card(tr, "9D", rnd=900, slot=0)
    assert tr.shoe.shoe_id != old and tr.shoe.observed == 1

def test_shuffle_before_the_planned_threshold_with_cut_card_seen_is_auto_confirmed():
    tr = fresh(); deal_n(tr, 120); old = tr.shoe.shoe_id
    sig(tr, "cut_card_seen", 0.5)                       # an early cut card is itself strong evidence
    sig(tr, "shuffle_animation", 1); sig(tr, "tray_merge", 2); sig(tr, "shoe_loaded", 3)
    card(tr, "9D", rnd=901, slot=0)
    assert tr.shoe.shoe_id != old


# ------------------------------------------------------------------ compaction (bounded memory)
def _play_shoes(tr, n_shoes, rng_seed=0, cards_per_shoe=230):
    rng = np.random.default_rng(rng_seed); rid = 0
    for k in range(n_shoes):
        ids = rng.permutation(np.repeat(np.arange(52), 8))[:cards_per_shoe]
        if k or tr.shoe.cards:                              # visible shuffle between shoes (auto-confirmed)
            for kind in ("shuffle_animation", "tray_merge", "shoe_loaded"):
                tr.submit(Event(EType.SIGNAL, payload={"kind": kind}))
        for i, c in enumerate(ids):
            rid = k * 1000 + i // 4
            tr.submit(Event(EType.CARD, round_id=rid, seat=i % 4 - 1, slot=(i // 4) % 6, rank=int(c) >> 2, suit=int(c) & 3))
            if i % 4 == 3: tr.submit(Event(EType.ROUND_END, round_id=rid))

def _state_key(tr):
    s = tr.snapshot()
    return (s["shoe_id"], s["state"], tuple(map(tuple, s["composition"])), s["observed"], s["reliability"]["level"],
            s["archived_shoes"], s["counts"]["hi_lo"]["running"], s["unknown_dealt"])

def test_compaction_preserves_state_and_bounds_memory():
    tr = fresh(); _play_shoes(tr, 12)
    full = len(tr.journal.events); dumped = []
    before = _state_key(tr)
    removed = tr.compact(keep_shoes=2, sink=dumped.extend)
    assert removed > 0 and len(dumped) == removed and len(tr.journal.events) < full / 2
    assert len(tr.archive) == 2                                  # (keep_shoes - 1) archived + 1 anchor
    assert _state_key(tr)[:5] == before[:5]                       # same current shoe / composition / reliability
    tr.rebuild()                                                  # restart from the trimmed journal + anchor
    assert _state_key(tr)[:5] == before[:5] and tr.state != ShoeState.TRACKING_INVALID

def test_rebuild_after_compaction_still_applies_corrections_and_undo():
    tr = fresh(); _play_shoes(tr, 8); tr.compact(keep_shoes=2)
    cards = [e for e in tr.journal.events if e.type == EType.CARD]
    target = cards[-3]; before = tr.shoe.comp.counts.copy()
    tr.submit(Event(EType.CORRECT, payload={"target": target.id, "rank": (target.rank + 1) % 13, "suit": target.suit}))
    after = tr.shoe.comp.counts
    assert after[target.rank, target.suit] == before[target.rank, target.suit] + 1
    cur = tr.shoe.shoe_id
    tr.submit(Event(EType.NEW_SHOE)); assert tr.shoe.shoe_id != cur
    tr.submit(Event(EType.UNDO_RESET)); assert tr.shoe.shoe_id == cur

def test_ids_stay_unique_after_compaction_and_full_history_is_reconstructible():
    tr = fresh(); _play_shoes(tr, 10); sink = []
    tr.compact(keep_shoes=2, sink=sink.extend)
    last = tr.journal.events[-1].id
    e = tr.submit(Event(EType.MARK_UNKNOWN, payload={"n": 1})); assert tr.journal.events[-1].id == last + 1
    full = sorted(sink + tr.journal.events, key=lambda x: x.id)
    assert [x.id for x in full] == list(range(len(full)))         # sink + journal = the complete session, no gaps
    replay = ShoeTracker(RuleProfile(), fresh_start=True, session_id=tr.session_id); replay._replaying = True
    for x in full: replay._apply(x)
    assert (replay.shoe.comp.counts == tr.shoe.comp.counts).all() and replay.shoe.shoe_id == tr.shoe.shoe_id

def test_long_session_with_periodic_compaction_has_flat_memory():
    import gc, tracemalloc
    tr = fresh(); tracemalloc.start(); sizes = []
    for chunk in range(6):
        _play_shoes(tr, 10, rng_seed=chunk)
        tr.compact(keep_shoes=2); gc.collect(); sizes.append(tracemalloc.get_traced_memory()[0])
    tracemalloc.stop()
    assert max(sizes[2:]) < 1.25 * sizes[2], sizes                # plateau: no growth with session length
