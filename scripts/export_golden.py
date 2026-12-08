"""Export strategy tables + golden vectors consumed by the TypeScript test-suite."""
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import numpy as np
from rule_profiles.profile import PRESETS, RuleProfile
from decision_engine.basic import load_or_build
from decision_engine.dealer import dealer_distribution
from decision_engine.ev import evaluate_actions, insurance_ev
from sidebet_engine import core
from shoe_tracker.composition import Composition
from shoe_tracker import counting

OUT = pathlib.Path(__file__).resolve().parent.parent / "extension"
(OUT / "src" / "data").mkdir(parents=True, exist_ok=True)

# 1) strategy tables for every preset (profile + table only: evs are not needed at runtime)
index = {}
for name, rules in PRESETS.items():
    s = load_or_build(rules)
    fn = name.replace(":", "-")
    (OUT / "src" / "data" / f"strategy-{fn}.json").write_text(json.dumps({"profile": s["profile"], "table": s["table"]}, separators=(",", ":")))
    index[name] = f"strategy-{fn}.json"
(OUT / "src" / "data" / "index.json").write_text(json.dumps(index))

# 2) golden vectors
rules = PRESETS["8D-S17-DAS-3:2"]; h17 = PRESETS["8D-H17-DAS-3:2"]
fresh10 = [32] * 9 + [128]
def rem(*vals, base=fresh10):
    c = list(base)
    for v in vals: c[v - 1] -= 1
    return c
rng = np.random.default_rng(7)
skew = [int(x) for x in rng.integers(5, 40, 9)] + [int(rng.integers(60, 140))]
G = {"dealer": [], "ev": [], "sidebets": [], "counting": [], "insurance": []}
for base_name, base in (("fresh", fresh10), ("skew", skew)):
    for up in (1, 6, 10):
        for hit in (False, True):
            for peek in (True, False):
                c = rem(up, base=base)
                p, bj = dealer_distribution(np.array(c), up, hit, peek)
                G["dealer"].append({"counts": c, "up": up, "hit17": hit, "peek": peek, "p": p.tolist(), "pbj": bj})
cases = [([10, 6], 10), ([10, 2], 4), ([5, 6], 6), ([8, 8], 10), ([1, 7], 2), ([1, 1], 6), ([10, 10], 6), ([9, 7], 1), ([9, 2], 7), ([2, 2], 5), ([3, 4, 5], 9)]
for base_name, base in (("fresh", fresh10), ("skew", skew)):
    for r_name, r in (("S17", rules), ("H17", h17)):
        for hand, up in cases:
            c = rem(*hand, up, base=base)
            if min(c) < 0: continue
            for depth in (2, 8):
                res = evaluate_actions(r, hand, up, c, depth=depth, can_double=len(hand) == 2, can_split=len(hand) == 2)
                G["ev"].append({"profile": r_name, "hand": hand, "up": up, "counts": c, "depth": depth,
                                "evs": {a.action: a.ev for a in res}, "exact": {a.action: a.exact for a in res}})
fresh = Composition.fresh(8).counts
skewed = fresh.copy(); skewed[9:13, :] = 2; skewed[0, :] = 8; skewed[:, 0] -= 3
for nm, m in (("fresh", fresh), ("skewed", skewed)):
    pp, t3 = core.perfect_pairs(m), core.twentyone_plus_three(m)
    G["sidebets"].append({"name": nm, "counts": m.tolist(), "pp": pp.probabilities, "pp_ev": pp.ev, "pp_var": pp.variance,
                          "t3": t3.probabilities, "t3_ev": t3.ev, "t3_var": t3.variance})
seen = np.full((13, 4), 8); seen[1:6, :] -= 1; seen[10, 0] -= 3; seen[0, 1] -= 2
for k in counting.TAGS:
    G["counting"].append({"system": k, "counts": seen.tolist(), "rc": counting.running_count(k, seen, 8), "tc": counting.true_count(k, seen, 8, True)})
for c in ([100] * 9 + [50], [10] * 9 + [60], rem(1, 10, 1)):
    G["insurance"].append({"counts": c, "ev": insurance_ev(c)})
(OUT / "tests" / "golden.json").write_text(json.dumps(G))
print({k: len(v) for k, v in G.items()}, list(index))
