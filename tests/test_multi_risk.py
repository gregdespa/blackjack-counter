import numpy as np, pytest
from rule_profiles.profile import RuleProfile
from shoe_tracker.composition import Composition
from multi_hand_engine.joint import estimate_joint, SeatState
from bankroll_simulator.allocation import AllocationInput, allocate
from bankroll_simulator import policies
from risk_engine.risk import *

R = RuleProfile()

def test_seats_sharing_a_dealer_are_positively_correlated():
    j = estimate_joint(R, Composition.fresh(8).counts, 3, n_rounds=12000, seed=5)
    k = 3
    c = j["corr"][:k, :k]
    off = c[np.triu_indices(k, 1)]
    assert (off > 0.05).all(), off            # same dealer => correlated outcomes, never independent

def test_covariance_changes_allocation_vs_independent_assumption():
    j = estimate_joint(R, Composition.fresh(8).counts, 2, n_rounds=6000, seed=1)
    mu = np.array([0.02, 0.02]); cov = j["cov"][:2, :2]
    corr_alloc = allocate(AllocationInput(mu, cov, ["a", "b"], 1000, max_bet=500, kappa=1.0, main_idx=[0, 1]))
    ind_alloc = allocate(AllocationInput(mu, np.diag(np.diag(cov)), ["a", "b"], 1000, max_bet=500, kappa=1.0, main_idx=[0, 1]))
    assert corr_alloc["total_stake"] < ind_alloc["total_stake"] - 1e-6      # correlation => less total stake

def test_negative_edge_gives_zero_allocation_and_sit_out():
    cov = np.eye(2) * 1.3
    a = allocate(AllocationInput(np.array([-0.005, -0.04]), cov, ["a", "b"], 1000, main_idx=[0]))
    assert a["sit_out"] and a["total_stake"] == 0

def test_constraints_respected():
    cov = np.eye(3) * 1.3; mu = np.array([0.03, 0.03, 0.03])
    a = allocate(AllocationInput(mu, cov, ["a", "b", "c"], 10000, min_bet=5, max_bet=50, kappa=1.0,
                                 exposure_cap=60, reserve_double=0.5, reserve_split=0.0, main_idx=[0, 1, 2]))
    assert a["exposure"] <= 60 + 1e-6
    assert all(v == 0 or 5 - 1e-9 <= v <= 50 + 1e-9 for v in a["stakes"].values())

def test_uncertainty_aware_allocation_is_more_conservative():
    cov = np.eye(1) * 1.3; mu = np.array([0.01])
    plain = allocate(AllocationInput(mu, cov, ["a"], 5000, max_bet=500, kappa=1.0, main_idx=[0]))
    safe = allocate(AllocationInput(mu, cov, ["a"], 5000, max_bet=500, kappa=1.0, main_idx=[0], mu_se=np.array([0.004]), z=1.5))
    assert safe["stakes"]["a"] < plain["stakes"]["a"]
    none = allocate(AllocationInput(mu, cov, ["a"], 5000, max_bet=500, kappa=1.0, main_idx=[0], mu_se=np.array([0.02]), z=1.0))
    assert none["sit_out"]

def test_fractional_kelly_is_smaller_than_full():
    cov = np.eye(1) * 1.3; mu = np.array([0.02])
    full = allocate(AllocationInput(mu, cov, ["a"], 5000, max_bet=900, kappa=1.0, main_idx=[0]))["stakes"]["a"]
    half = allocate(AllocationInput(mu, cov, ["a"], 5000, max_bet=900, kappa=0.5, main_idx=[0]))["stakes"]["a"]
    assert half == pytest.approx(full / 2, rel=0.02) and full == pytest.approx(5000 * 0.02 / 1.3, rel=0.02)

def test_bet_policies_never_increase_after_losses():
    """No martingale / loss chasing: a policy's stake may only depend on the public composition and on the
    CURRENT bankroll, and must be non-decreasing in the bankroll (so after a loss it can only shrink)."""
    import inspect
    from simulator.game import Game
    g = Game(R, seed=1)
    for _ in range(40): g.observe_round(None) if False else g.play_round([__import__("simulator.game", fromlist=["Bets"]).Bets(1.0)], __import__("simulator.game", fromlist=["BasicPolicy"]).BasicPolicy(R))
    for name in ("flat", "hilo_ramp", "hilo_wong", "composition_kelly", "composition_half_kelly", "composition_constrained", "composition_uncertainty"):
        pol = policies.make_bet_policy(name, R)
        params = inspect.signature(pol.bets).parameters
        assert set(params) <= {"game", "n_seats", "bankroll"}, params          # no loss / history argument exists
        stakes = [pol.bets(g, 2, b)[0].main for b in (50, 100, 400, 1000, 5000, 20000)]
        assert stakes == sorted(stakes), (name, stakes)                          # monotone in bankroll

def test_composition_policy_sits_out_on_negative_edge_and_bets_on_positive():
    from simulator.game import Game
    g = Game(R, seed=2); pol = policies.make_bet_policy("composition_half_kelly", R)
    assert pol.bets(g, 1, 1000)[0].main == 0          # fresh shoe: house edge => sit out (allowed)
    g.seen10 = [20, 0, 0, 0, 0, 0, 0, 0, 0, 0]; g.seen10[1:6] = [30, 30, 30, 30, 30]   # lots of low cards gone
    g.seen_n = sum(g.seen10)
    assert pol.bets(g, 1, 1000)[0].main > 0

def test_risk_helpers():
    assert risk_of_ruin_gaussian(0.0, 1.0, 100) == 1.0
    assert risk_of_ruin_gaussian(0.01, 1.3, 1000) == pytest.approx(np.exp(-2 * 0.01 * 1000 / 1.3))
    p = np.array([0, 5, 2, 8, 1]); assert max_drawdown(p) == 7
    assert kelly_fraction(-1, 1) == 0
    s = simulate_paths(0.0, 1.0, 1000, 500, 20.0, loss_limit=10, seed=1)
    assert s["p_ruin"] > 0 and s["drawdown_p95"] >= s["drawdown_p50"]

def test_seat_state_values():
    s = SeatState(0, 0, cards=[0 * 4, 5 * 4]); assert s.hard_soft() == (17, "soft")
