import time, numpy as np, pytest
from rule_profiles.profile import RuleProfile
from decision_engine.engine import DecisionEngine, DecisionRequest
from decision_engine.ev import evaluate_actions, insurance_ev, blackjack_ev
from decision_engine import deviations

R = RuleProfile()
FRESH = np.array([32] * 9 + [128])

def counts_after(*vals, base=FRESH):
    c = base.copy()
    for v in vals: c[v - 1] -= 1
    return c

@pytest.fixture(scope="module")
def eng(): return DecisionEngine(R)

def req(hand, up, c=None, **kw):
    c = counts_after(*hand, up) if c is None else c
    return DecisionRequest(hand=hand, up=up, counts10=list(c), **kw)

def test_level1_is_instant_and_matches_reference(eng):
    t = time.perf_counter(); a = eng.level1(req([10, 6], 10)); dt = (time.perf_counter() - t) * 1e3
    assert a == "HIT" and dt < 5          # spec: reference answer < 5 ms

def test_level3_agrees_with_basic_on_fresh_shoe(eng):
    for hand, up, exp in [([10, 2], 4, "STAND"), ([5, 6], 6, "DOUBLE"), ([8, 8], 10, "SPLIT"), ([10, 10], 6, "STAND")]:
        r = eng.decide(req(hand, up, max_level=3, budget_ms=2000)); assert r.action == exp, (hand, up, r.action, r.evs)

def test_extreme_composition_changes_decision(eng):
    # 16 vs 10 with a ten-rich shoe: stand (hitting busts more) ; with tens removed: hit
    ten_rich = FRESH.copy(); ten_rich[:6] -= 20          # remove many small cards
    r = eng.decide(req([10, 6], 10, counts_after(10, 6, 10, base=ten_rich), max_level=3, budget_ms=3000))
    assert r.action == "STAND"
    ten_poor = FRESH.copy(); ten_poor[9] -= 60
    r2 = eng.decide(req([10, 6], 10, counts_after(10, 6, 10, base=ten_poor), max_level=3, budget_ms=3000))
    assert r2.action == "HIT"

def test_probabilities_are_coherent():
    res = evaluate_actions(R, [10, 6], 10, counts_after(10, 6, 10), depth=8)
    for a in res:
        if a.action in ("STAND", "HIT"):
            assert a.p_win + a.p_lose + a.p_push == pytest.approx(1.0, abs=1e-9)
            assert 0 <= a.p_bust <= a.p_lose + 1e-12

def test_stand_ev_matches_hand_calculation():
    # Player 20 vs dealer 6 on an 8-deck shoe: EV ~ +0.70 (published ~0.70)
    st = [a for a in evaluate_actions(R, [10, 10], 6, counts_after(10, 10, 6)) if a.action == "STAND"][0]
    assert st.ev == pytest.approx(0.70, abs=0.02)

def test_double_is_two_units_and_split_commits_two_units():
    res = {a.action: a for a in evaluate_actions(R, [5, 6], 6, counts_after(5, 6, 6), depth=8)}
    assert res["DOUBLE"].p_win > 0.5 and abs(res["DOUBLE"].ev) <= 2.0
    sp = {a.action: a for a in evaluate_actions(R, [8, 8], 6, counts_after(8, 8, 6), depth=6)}
    assert abs(sp["SPLIT"].ev) <= 2.0

def test_insurance_breaks_even_at_one_third_tens():
    c = np.array([100] * 9 + [50])      # p(ten)=50/950
    assert insurance_ev(c) < 0
    c2 = np.array([10] * 9 + [60]); assert insurance_ev(c2) > 0     # p = 60/150 > 1/3
    assert insurance_ev(np.array([2] * 9 + [1])) == pytest.approx(0.5 * (3 * 1 / 19 - 1))

def test_even_money_vs_blackjack_ev():
    ten_rich = np.array([10] * 9 + [60])
    r = blackjack_ev(R, 1, ten_rich); assert r["take_even_money"]
    fresh = blackjack_ev(R, 1, counts_after(1, 10, 1)); assert not fresh["take_even_money"]

def test_deviations_gated_by_rules():
    ok, _ = deviations.applicable(R); assert ok
    assert not deviations.applicable(RuleProfile(dealer_hits_soft_17=True))[0]
    assert not deviations.applicable(RuleProfile(decks=2))[0]
    assert not deviations.applicable(RuleProfile(european_no_hole_card=True))[0]
    assert deviations.apply_deviation(RuleProfile(dealer_hits_soft_17=True), [10, 6], 10, "HIT", 5.0)[1] is None
    assert deviations.apply_deviation(R, [10, 6], 10, "HIT", 1.0) == ("STAND", "16v10")
    assert deviations.apply_deviation(R, [10, 6], 10, "HIT", -1.0)[1] is None

def test_stale_and_invalid_handling(eng):
    r = eng.decide(req([10, 6], 10, state_version=3, max_level=2), current_version=4); assert r.stale
    r2 = eng.decide(req([10, 6], 10, shoe_reliability="INVALID", max_level=3)); assert r2.action == "INDETERMINATE" and r2.color == "gray"

def test_time_budget_is_respected(eng):
    t = time.perf_counter(); r = eng.decide(req([10, 6], 10, max_level=3, budget_ms=15)); dt = (time.perf_counter() - t) * 1e3
    assert dt < 120 and r.level >= 1        # never blocks; degrades gracefully

def test_cancel_stops_work(eng):
    r = eng.decide(req([10, 6], 10, max_level=3, budget_ms=5000), cancel=lambda: True)
    assert r.level < 3 or r.evs == {}


def test_multiple_consecutive_splits_respect_the_limit_and_settle():
    from simulator.game import Game, Bets, BasicPolicy
    class AlwaysSplit(BasicPolicy):
        def action(self, ctx): return "SPLIT" if "SPLIT" in ctx.legal else super().action(ctx)
    rules = RuleProfile(resplit_aces=True, max_split_hands=4)
    g = Game(rules, seed=12); pol = AlwaysSplit(rules); max_hands = 0; n_split_rounds = 0
    for _ in range(40000):
        o = g.play_round([Bets(1.0)], pol)
        max_hands = max(max_hands, o["n_hands"]); n_split_rounds += o["n_hands"] > 1
        assert abs(o["seats"][0]["main"]) <= 8.0 + 1e-9          # at most 4 hands x (1 or 2 units after double)
    assert max_hands == 4 and n_split_rounds > 1000              # re-splits up to the limit really happen
