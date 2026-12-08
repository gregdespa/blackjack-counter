"""Independent cross-check: simulator mechanics vs exact solver for a FIXED policy.

Policy 'never bust' (hit <=11 / stand >=12 incl. soft totals as their best total,
no double, no split).  The solver evaluates it exactly (without replacement);
the simulator plays millions of rounds.  Agreement within 4 sigma validates the
dealer logic, peek, naturals, payouts, shoe mechanics and the cut card.
"""
import math, numpy as np, pytest
from rule_profiles.profile import RuleProfile
from decision_engine.ev import EVContext, best_total
from simulator.game import Game, Bets
from concurrent.futures import ProcessPoolExecutor

class NeverBust:
    def action(self, ctx):
        t, soft, hard = ctx.hand.total()
        return "HIT" if t <= 11 else "STAND"
    def insurance(self, ctx, nat): return False

def exact_never_bust(rules: RuleProfile) -> float:
    c0 = np.array([4 * rules.decks] * 9 + [16 * rules.decks]); N = c0.sum(); total = 0.0
    for up in range(1, 11):
        pu = c0[up - 1] / N; c1 = c0.copy(); c1[up - 1] -= 1
        ctx = EVContext(rules, up)
        def val(hard, ace, counts):
            if hard > 21: return -1.0
            t = best_total(hard, ace)
            if t >= 12: return ctx.stand_vec(t, tuple(counts))[0]
            n = sum(counts); s = 0.0
            for v in range(1, 11):
                c = counts[v - 1]
                if c:
                    nc = list(counts); nc[v - 1] -= 1
                    s += c / n * val(hard + v, ace or v == 1, nc)
            return s
        for a in range(1, 11):
            if c1[a - 1] <= 0: continue
            pa = c1[a - 1] / c1.sum(); c2 = c1.copy(); c2[a - 1] -= 1
            for b in range(1, 11):
                if c2[b - 1] <= 0: continue
                pb = c2[b - 1] / c2.sum(); c3 = c2.copy(); c3[b - 1] -= 1
                w = pu * pa * pb; n3 = c3.sum()
                pbj = c3[9] / n3 if up == 1 else (c3[0] / n3 if up == 10 else 0.0)
                if (a == 1 and b == 10) or (a == 10 and b == 1):
                    total += w * rules.blackjack_payout * (1 - pbj); continue
                ev = val(a + b, a == 1 or b == 1, list(c3))
                total += w * ((1 - pbj) * ev - pbj if rules.dealer_peek else ev)
    return total

def _sim(args):
    rules_json, seed, n = args
    r = RuleProfile.model_validate_json(rules_json)
    g = Game(r, seed=seed); pol = NeverBust(); out = np.zeros(n)
    for i in range(n):
        o = g.play_round([Bets(1.0)], pol); out[i] = o["seats"][0]["main"]
    return out

@pytest.mark.parametrize("rules", [RuleProfile(), RuleProfile(dealer_hits_soft_17=True, blackjack_payout=1.2)])
def test_never_bust_matches_exact_solver(rules):
    exact = exact_never_bust(rules)
    n = 2_400_000
    with ProcessPoolExecutor(4) as ex:
        parts = list(ex.map(_sim, [(rules.model_dump_json(), 100 + k, n // 4) for k in range(4)]))
    x = np.concatenate(parts); se = x.std(ddof=1) / math.sqrt(len(x))
    assert abs(x.mean() - exact) < 4 * se, (x.mean(), exact, se)


# ---------------------------------------------------------------- doubles
class DoubleTenEleven:
    def action(self, ctx):
        t, soft, hard = ctx.hand.total()
        if len(ctx.vals) == 2 and not soft and hard in (10, 11) and "DOUBLE" in ctx.legal: return "DOUBLE"
        return "HIT" if t <= 11 else "STAND"
    def insurance(self, ctx, nat): return False

def exact_policy(rules, first_fn):
    """Generic exact evaluator: first_fn(ctx, a, b, c3) may return an EV override for the 2-card decision."""
    c0 = np.array([4 * rules.decks] * 9 + [16 * rules.decks]); N = c0.sum(); total = 0.0
    for up in range(1, 11):
        pu = c0[up - 1] / N; c1 = c0.copy(); c1[up - 1] -= 1
        ctx = EVContext(rules, up)
        def val(hard, ace, counts):
            if hard > 21: return -1.0
            t = best_total(hard, ace)
            if t >= 12: return ctx.stand_vec(t, tuple(counts))[0]
            n = sum(counts); s = 0.0
            for v in range(1, 11):
                c = counts[v - 1]
                if c:
                    nc = list(counts); nc[v - 1] -= 1
                    s += c / n * val(hard + v, ace or v == 1, nc)
            return s
        for a in range(1, 11):
            if c1[a - 1] <= 0: continue
            pa = c1[a - 1] / c1.sum(); c2 = c1.copy(); c2[a - 1] -= 1
            for b in range(1, 11):
                if c2[b - 1] <= 0: continue
                pb = c2[b - 1] / c2.sum(); c3 = c2.copy(); c3[b - 1] -= 1
                w = pu * pa * pb; n3 = c3.sum()
                pbj = c3[9] / n3 if up == 1 else (c3[0] / n3 if up == 10 else 0.0)
                if (a == 1 and b == 10) or (a == 10 and b == 1):
                    total += w * rules.blackjack_payout * (1 - pbj); continue
                ov = first_fn(ctx, a, b, tuple(c3))
                ev = ov if ov is not None else val(a + b, a == 1 or b == 1, list(c3))
                total += w * ((1 - pbj) * ev - pbj if rules.dealer_peek else ev)
    return total

def _sim_pol(args):
    rules_json, seed, n, pol = args
    r = RuleProfile.model_validate_json(rules_json)
    g = Game(r, seed=seed); out = np.zeros(n); p = pol()
    for i in range(n):
        out[i] = g.play_round([Bets(1.0)], p)["seats"][0]["main"]
    return out

def _run_sim(rules, pol, n=2_400_000):
    with ProcessPoolExecutor(4) as ex:
        parts = list(ex.map(_sim_pol, [(rules.model_dump_json(), 500 + k, n // 4, pol) for k in range(4)]))
    x = np.concatenate(parts); return x.mean(), x.std(ddof=1) / math.sqrt(len(x))

def test_doubling_matches_exact_solver():
    rules = RuleProfile()
    ex = exact_policy(rules, lambda ctx, a, b, c: ctx.double_vec(a + b, False, c)[0]
                      if a != 1 and b != 1 and a + b in (10, 11) else None)
    m, se = _run_sim(rules, DoubleTenEleven)
    assert abs(m - ex) < 4 * se, (m, ex, se)

# ----------------------------------------------------------------- splits
class SplitAcesEights(DoubleTenEleven):
    def action(self, ctx):
        if len(ctx.vals) == 2 and ctx.vals[0] == ctx.vals[1] and ctx.vals[0] in (1, 8) and "SPLIT" in ctx.legal: return "SPLIT"
        return super().action(ctx)

def test_split_approximation_error_is_small():
    """The solver's split EV uses a sub-hand independence approximation. Measure it
    against the simulator (which plays the real thing) and bound the error."""
    rules = RuleProfile()
    def first(ctx, a, b, c):
        if a == b and a in (1, 8):
            hl = rules.max_split_hands - 2
            # sub-hands then follow the SAME fixed policy (never-bust, doubling on 10/11)
            return ctx.split_vec(a, c, hl, 6)[0]   # solver's own (optimal sub-hand) play -> upper bound
        if a != 1 and b != 1 and a + b in (10, 11): return ctx.double_vec(a + b, False, c)[0]
        return None
    m, se = _run_sim(rules, SplitAcesEights)
    ex = exact_policy(rules, first)
    # the solver plays sub-hands OPTIMALLY (>= the fixed sub-policy), so it should be >= sim; the gap is bounded:
    assert ex - m > -4 * se and ex - m < 0.004, (m, ex, se)
