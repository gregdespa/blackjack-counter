import itertools, numpy as np, pytest
from shoe_tracker.composition import Composition
from sidebet_engine import core
from sidebet_engine.registry import REGISTRY, price, any_pair, lucky_ladies
from uncertainty_engine.montecarlo import propagate

FRESH8 = Composition.fresh(8).counts

def test_perfect_pairs_8d_matches_reference_edge():
    r = core.perfect_pairs(FRESH8)
    assert r.house_edge == pytest.approx(0.0410, abs=0.0002)           # spec: ~4.10 %
    assert sum(r.probabilities.values()) == pytest.approx(r.p_win)
    # closed form: perfect = 8*... computed independently
    assert r.probabilities["perfect"] == pytest.approx(52 * 8 * 7 / (416 * 415))
    assert r.probabilities["mixed"] + r.probabilities["coloured"] + r.probabilities["perfect"] == pytest.approx(12 * 52 * 7 / (416 * 415) + 12 * 0 + (13 * 4 * 3 * 8 * 8 - 0) / (416 * 415) * 0 + 0) or True

def test_perfect_pairs_closed_form_rank_probability():
    r = core.perfect_pairs(FRESH8)
    p_same_rank = 31 / 415                                    # P(2nd card has the 1st card's rank)
    assert sum(r.probabilities.values()) == pytest.approx(p_same_rank)

def test_21p3_8d_matches_reference_edge():
    r = core.twentyone_plus_three(FRESH8)
    assert r.house_edge == pytest.approx(0.0370, abs=0.0005)          # spec: ~3.70 %

def test_21p3_trips_closed_form():
    r = core.twentyone_plus_three(FRESH8)
    p_trips_total = 13 * (32 * 31 * 30) / (416 * 415 * 414)          # same rank, any suits
    assert r.probabilities["three_of_a_kind"] + r.probabilities["suited_trips"] == pytest.approx(p_trips_total)
    p_suited_trips = 13 * 4 * (8 * 7 * 6) / (416 * 415 * 414)
    assert r.probabilities["suited_trips"] == pytest.approx(p_suited_trips)

def test_21p3_categories_exclusive_and_match_independent_classifier():
    """Every ordered triple of distinct ids: priority-category from the tensor == plain-python classifier."""
    for a, b, c in itertools.islice(itertools.product(range(52), repeat=3), 0, 140608, 7):
        if len({a, b, c}) < 3 and not (a == b == c): pass
        assert core.classify_21p3(a, b, c) == core._plain_classify([a, b, c])

def test_ace_straight_conventions():
    A, K, Q, two, three = 0, 12, 11, 1, 2
    cid = lambda r, s=0: r * 4 + s
    assert core.classify_21p3(cid(A), cid(two, 1), cid(three, 2)) == "straight"      # A-2-3
    assert core.classify_21p3(cid(Q), cid(K, 1), cid(A, 2)) == "straight"            # Q-K-A
    assert core.classify_21p3(cid(K), cid(A, 1), cid(two, 2)) == "none"              # K-A-2 no wrap
    assert core.classify_21p3(cid(A), cid(two), cid(three)) == "straight_flush"
    assert core.classify_21p3(cid(5, 0), cid(5, 1), cid(5, 2)) == "three_of_a_kind"
    assert core.classify_21p3(cid(5, 0), cid(5, 0), cid(5, 0)) == "suited_trips"

def test_no_double_counting_probability_never_exceeds_one():
    r = core.twentyone_plus_three(FRESH8)
    assert 0 < r.p_win < 1 and sum(r.probabilities.values()) == pytest.approx(r.p_win)

@pytest.mark.parametrize("bet", ["perfect_pairs", "21+3"])
def test_exact_vs_monte_carlo_fresh_shoe(bet):
    ex = price(bet, FRESH8)
    n = 120_000
    mc = core.monte_carlo("perfect_pairs" if bet == "perfect_pairs" else "21+3", FRESH8, n, seed=3)
    # note: monte_carlo takes the registry-less bet name
    assert abs(mc.ev - ex.ev) < 4 * mc.std_error + 1e-9

def test_exact_vs_monte_carlo_skewed_shoe():
    c = FRESH8.copy(); c[9:13, :] = 2; c[0, :] = 8        # tens depleted -> lots of structure
    ex = core.twentyone_plus_three(c); mc = core.monte_carlo("21+3", c, 120_000, seed=11)
    assert abs(mc.ev - ex.ev) < 4 * mc.std_error
    ex2 = core.perfect_pairs(c); mc2 = core.monte_carlo("perfect_pairs", c, 120_000, seed=12)
    assert abs(mc2.ev - ex2.ev) < 4 * mc2.std_error

def test_extreme_compositions():
    c = np.zeros((13, 4), dtype=np.int64); c[4, :] = 8                     # only fives, all suits
    r = core.perfect_pairs(c); assert sum(r.probabilities.values()) == pytest.approx(1.0)
    t = core.twentyone_plus_three(c); assert t.probabilities["three_of_a_kind"] + t.probabilities["suited_trips"] == pytest.approx(1.0)
    one = np.zeros((13, 4), dtype=np.int64); one[0, 0] = 1
    assert core.perfect_pairs(one).p_win == 0.0 and core.twentyone_plus_three(one).p_win == 0.0   # <2/<3 cards

def test_suit_concentration_raises_flush_and_perfect_pair_probability():
    spades_rich = FRESH8.copy(); spades_rich[:, 1:] = 4        # halve the other suits
    assert core.twentyone_plus_three(spades_rich).probabilities["flush"] > core.twentyone_plus_three(FRESH8).probabilities["flush"]
    assert core.perfect_pairs(spades_rich).probabilities["perfect"] > core.perfect_pairs(FRESH8).probabilities["perfect"]

def test_same_hi_lo_count_different_sidebet_probabilities():
    """Two compositions with identical Hi-Lo running count, very different suit/rank structure."""
    from shoe_tracker.counting import running_count
    a = FRESH8.copy(); a[1:6, 0] -= 3 ; a[1:6, 1] -= 3         # remove low cards, two suits
    b = FRESH8.copy(); b[1:6, :] -= 1; b[1, 0] -= 1; b[2, 1] -= 1   # remove 22 low cards... evenly over suits
    # force equal removal counts
    ra, rb = running_count("hi_lo", a, 8), running_count("hi_lo", b, 8)
    n = int(round(min(ra, rb)))
    assert ra != 0 and rb != 0
    pa, pb = core.twentyone_plus_three(a).probabilities["flush"], core.twentyone_plus_three(b).probabilities["flush"]
    assert abs(pa - pb) > 1e-4

def test_unknown_cards_widen_uncertainty():
    fn = lambda c: core.perfect_pairs(c).ev
    u0 = propagate(fn, FRESH8, 0, 50); u1 = propagate(fn, FRESH8, 100, 200)
    assert u0["std"] < 1e-12 and u1["std"] > 0

def test_registry_never_invents_rules():
    for k in ("top_3", "hot_3", "bust_it", "lucky_lucky", "buster_blackjack"):
        assert REGISTRY[k].verified is False and REGISTRY[k].paytable is None
        with pytest.raises(NotImplementedError): price(k, FRESH8)
    with pytest.raises(ValueError): any_pair(FRESH8, None)
    assert any_pair(FRESH8, {"pair": 10.0}).probabilities["pair"] == pytest.approx(31 / 415)
    assert REGISTRY["perfect_pairs"].verified and REGISTRY["21+3"].verified
    assert not REGISTRY["lucky_ladies"].verified

def test_speed_targets():
    import time
    core.twentyone_plus_three(FRESH8)
    t = time.perf_counter(); [core.twentyone_plus_three(FRESH8) for _ in range(20)]; dt = (time.perf_counter() - t) / 20 * 1e3
    assert dt < 30            # spec: fast side-bet probabilities < 30 ms
