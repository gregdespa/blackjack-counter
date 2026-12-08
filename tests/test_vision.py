import numpy as np, cv2, pytest
from vision import classify as C
from vision.detect import detect
from vision.track import CardTracker
from vision.video import frames_for_rounds, VideoCfg, FrameGate, FRAME_W, scene, slot_position
from vision.render import render_card, paste_card, felt, TEST_STYLES
from shoe_tracker.tracker import ShoeTracker
from shoe_tracker.events import EType
from rule_profiles.profile import RuleProfile

@pytest.fixture(scope="module", params=["template", "onnx"])
def clf(request): return C.default_classifier(request.param)

def frames_of(cards, style=5, seed=1, **kw):
    cfg = VideoCfg(style=style, seed=seed, **kw)
    return cfg, [f for f, _ in frames_for_rounds([cards], cfg)]

def run(frames, clf, **trk_kw):
    trk = CardTracker(min_conf=clf.min_conf, **trk_kw); evs = []
    for i, f in enumerate(frames): evs += trk.update(detect(f, clf), ts=i / 30)
    return evs

def test_crop_accuracy_on_unseen_styles(clf):
    from vision.dataset import make_split
    d = make_split(600, TEST_STYLES, 4242)
    ok = 0
    for i in range(len(d["r"])):
        pr, ps = clf.predict(d["R"][i].reshape(C.PS, C.PS), d["S"][i][:-1].reshape(C.PS, C.PS), bool(d["S"][i][-1]))
        ok += int(pr.argmax() == d["r"][i] and ps.argmax() == d["s"][i])
    assert ok / len(d["r"]) > 0.93

def test_card_visible_500_frames_emits_exactly_one_event(clf):
    cfg, fr = frames_of([(0, 0, 12, 0)])
    still = fr[cfg.gap + 20]
    trk = CardTracker(min_conf=clf.min_conf); evs = []
    for i in range(500):
        noisy = np.clip(still.astype(np.int16) + np.random.default_rng(i).integers(-3, 4, still.shape), 0, 255).astype(np.uint8)
        evs += [e for e in trk.update(detect(noisy, clf), ts=i / 30) if e.type == EType.CARD]
    assert len(evs) == 1 and (evs[0].rank, evs[0].suit) == (12, 0)

def test_two_identical_cards_different_positions_count_twice(clf):
    cfg, fr = frames_of([(0, 0, 4, 1), (1, 0, 4, 1)])
    evs = [e for e in run(fr, clf) if e.type == EType.CARD]
    assert len(evs) == 2 and all((e.rank, e.suit) == (4, 1) for e in evs)
    shoe = ShoeTracker(RuleProfile(), fresh_start=True)
    for e in evs: shoe.submit(e)
    assert shoe.shoe.comp.counts[4, 1] == 6

def test_occlusion_by_hand_does_not_double_count(clf):
    cards = [(0, 0, 9, 2), (-1, 0, 3, 3), (0, 1, 0, 0), (1, 0, 11, 1)]
    cfg = VideoCfg(style=5, seed=3, occlusion_rate=1.0)
    fr = [f for f, _ in frames_for_rounds([cards], cfg)]
    evs = [e for e in run(fr, clf) if e.type == EType.CARD]
    assert sorted((e.rank, e.suit) for e in evs) == sorted((r, s) for _, _, r, s in cards)

def test_face_down_card_is_never_counted(clf):
    rng = np.random.default_rng(0); img = felt(540, 960, rng)
    from vision.video import _back
    paste_card(img, _back(), 300, 300, 0, 0.6); paste_card(img, render_card(7, 2, 5), 600, 300, 3, 0.6)
    trk = CardTracker(min_conf=clf.min_conf); evs = []
    for i in range(30): evs += trk.update(detect(img, clf), ts=i)
    assert [(e.rank, e.suit) for e in evs if e.type == EType.CARD] == [(7, 2)]

def test_resolution_change_and_zoom(clf):
    cards = [(0, 0, 5, 3), (-1, 0, 12, 2)]
    cfg, fr = frames_of(cards)
    for s in (0.7, 1.0, 1.3):
        small = [cv2.resize(f, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR) for f in fr]
        evs = [e for e in run(small, clf) if e.type == EType.CARD]
        assert sorted((e.rank, e.suit) for e in evs) == sorted((r, s_) for _, _, r, s_ in cards), s

def test_identical_frames_are_skipped():
    cfg, fr = frames_of([(0, 0, 1, 1)])
    g = FrameGate(); [g.changed(f) for f in fr]
    assert g.skipped / g.total > 0.5

def test_round_segmentation_and_new_round_ids(clf):
    cfg = VideoCfg(style=5, seed=2)
    rounds = [[(0, 0, 2, 0), (-1, 0, 8, 1)], [(0, 0, 2, 0), (-1, 0, 8, 1)]]       # same cards again in round 2
    fr = [f for f, _ in frames_for_rounds(rounds, cfg)]
    evs = run(fr, clf)
    cards = [e for e in evs if e.type == EType.CARD]
    assert len(cards) == 4 and {e.round_id for e in cards} == {1, 2}              # not deduplicated across rounds
    assert sum(e.type == EType.ROUND_END for e in evs) >= 1

def test_wrong_reading_is_flagged_by_confidence_and_correctable():
    shoe = ShoeTracker(RuleProfile(), fresh_start=True)
    from shoe_tracker.events import Event
    shoe.submit(Event(EType.CARD, round_id=1, seat=0, slot=0, rank=5, suit=0, confidence=0.55, provenance="vision"))
    assert shoe.snapshot()["reliability"]["level"] == "ESTIMATED"
    shoe.submit(Event(EType.CORRECT, payload={"target": 0, "rank": 5, "suit": 2}))
    assert shoe.shoe.comp.counts[5, 2] == 7 and shoe.shoe.comp.counts[5, 0] == 8
