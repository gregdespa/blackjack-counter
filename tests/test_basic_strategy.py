"""Generated basic strategy vs the published 8-deck S17 DAS no-surrender table
(Wizard of Odds / standard casino charts, transcribed from memory: columns are
dealer upcards 2,3,4,5,6,7,8,9,10,A)."""
import pytest
from rule_profiles.profile import RuleProfile
from decision_engine.basic import BasicStrategy, UPS

H, S, D, P = "HIT", "STAND", "DOUBLE", "SPLIT"
def row(s):  # compact string -> list of actions
    return [{"H": H, "S": S, "D": D, "P": P}[c] for c in s.replace(" ", "")]

HARD = {9: "HDDDDHHHHH", 10: "DDDDDDDDHH", 11: "DDDDDDDDDH", 12: "HHSSSHHHHH",
        13: "SSSSSHHHHH", 14: "SSSSSHHHHH", 15: "SSSSSHHHHH", 16: "SSSSSHHHHH",
        17: "SSSSSSSSSS"}
SOFT = {13: "HHHDDHHHHH", 14: "HHHDDHHHHH", 15: "HHDDDHHHHH", 16: "HHDDDHHHHH",
        17: "HDDDDHHHHH", 18: "SDDDDSSHHH", 19: "SSSSSSSSSS", 20: "SSSSSSSSSS"}
PAIR = {1: "PPPPPPPPPP", 2: "PPPPPPHHHH", 3: "PPPPPPHHHH", 4: "HHHPPHHHHH",
        5: "DDDDDDDDHH", 6: "PPPPPHHHHH", 7: "PPPPPPHHHH", 8: "PPPPPPPPPP",
        9: "PPPPPSPPSS", 10: "SSSSSSSSSS"}


@pytest.fixture(scope="module")
def bs():
    return BasicStrategy(RuleProfile())


def _cells(bs, kind, key, exp):
    got = [bs.t[kind][str(key)][str(u)] for u in UPS]
    return got, row(exp)


@pytest.mark.parametrize("total", sorted(HARD))
def test_hard(bs, total):
    got, exp = _cells(bs, "hard", total, HARD[total]); assert got == exp, (total, got)


@pytest.mark.parametrize("total", sorted(SOFT))
def test_soft(bs, total):
    got, exp = _cells(bs, "soft", total, SOFT[total]); assert got == exp, (total, got)


@pytest.mark.parametrize("v", sorted(PAIR))
def test_pairs(bs, v):
    got, exp = _cells(bs, "pair", v, PAIR[v]); assert got == exp, (v, got)


def test_lookup_api(bs):
    assert bs.action([10, 6], 10) == "HIT"
    assert bs.action([10, 6], 6) == "STAND"
    assert bs.action([8, 8], 10) == "SPLIT"
    assert bs.action([5, 3, 3], 6, first_decision=False) in ("HIT", "STAND")
    assert bs.action([10, 7], 1) == "STAND"
