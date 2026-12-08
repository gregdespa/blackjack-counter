"""Deterministic blackjack table simulator.

The analysis stack never sees `Game._shoe`: it only receives face-up cards
through `Game.events` (ground truth is private; `Truth` is for validators).
"""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from rule_profiles.profile import RuleProfile
from shoe_tracker.cards import RANK_VALUE
from sidebet_engine.core import classify_21p3, PP_PAYS, T3_PAYS
from shoe_tracker.cards import SUIT_COLOR

VAL = [int(v) for v in RANK_VALUE]          # rank -> value
HILO = [-1, 1, 1, 1, 1, 1, 0, 0, 0, -1, -1, -1, -1]


@dataclass
class Bets:
    main: float = 0.0
    pp: float = 0.0
    t3: float = 0.0


@dataclass
class Hand:
    cards: list            # card ids
    vals: list             # card values
    stake: float = 1.0     # multiplier on main bet (2 after double)
    from_split: bool = False
    split_aces: bool = False
    done: bool = False
    surrendered: bool = False
    doubled: bool = False

    def total(self):
        h = sum(self.vals); soft = 1 in self.vals and h + 10 <= 21
        return (h + 10 if soft else h), soft, h

    @property
    def natural(self):
        return len(self.vals) == 2 and not self.from_split and self.total()[0] == 21


@dataclass
class Ctx:
    """Decision context handed to policies (only public information)."""
    game: "Game"
    seat: int
    hand: Hand
    up: int
    legal: list
    first: bool
    insurance_offered: bool = False

    @property
    def vals(self): return self.hand.vals
    @property
    def tc(self): return self.game.hi_lo_tc()
    def counts10(self): return self.game.unseen10()


class Game:
    def __init__(self, rules: RuleProfile, seed: int = 0, rank_error: float = 0.0, miss_rate: float = 0.0):
        self.rules = rules
        self.rng = np.random.default_rng(seed)
        # recognition faults only corrupt the analyst's BELIEF; they use their own RNG so the card sequence is
        # identical for a given seed whatever the error rate (paired comparisons)
        self.nrng = np.random.default_rng(seed + 977)
        self.rank_error, self.miss_rate = rank_error, miss_rate
        self.decks = rules.decks
        self.total_cards = 52 * rules.decks
        self.round_id = 0
        self.events: list[tuple] = []          # (round, seat, slot, rank, suit) face-up cards
        self._slot: dict = {}
        self.shoes_played = 0
        self._shuffle()

    # ------------------------------------------------------------- shoe
    def _shuffle(self):
        ids = np.repeat(np.arange(52), self.decks)
        self.rng.shuffle(ids)
        self._shoe = ids.tolist()
        self._pos = 0
        self.rc = 0
        self.seen10 = [0] * 10
        self.seen_n = 0
        self.shoes_played += 1
        self.cut_reached = False
        self.just_shuffled = True

    def need_shuffle(self) -> bool:
        return self._pos >= self.rules.penetration * self.total_cards or self._pos > self.total_cards - 20

    def _draw(self):
        c = self._shoe[self._pos]; self._pos += 1
        return c

    def _see(self, c, round_id, seat, slot=None):
        slot = self._slot.get(seat, 0); self._slot[seat] = slot + 1   # unique per (round, seat)
        r = c >> 2
        self.events.append((round_id, seat, slot, r, c & 3))           # ground-truth event stream
        if self.miss_rate and self.nrng.random() < self.miss_rate:
            return                                                     # card never registered by the analyst
        if self.rank_error and self.nrng.random() < self.rank_error:
            r = int(self.nrng.integers(13))                            # misread rank
        self.rc += HILO[r]; self.seen10[VAL[r] - 1] += 1; self.seen_n += 1

    @property
    def cards_left(self): return self.total_cards - self._pos

    def unseen10(self):
        base = [4 * self.decks] * 9 + [16 * self.decks]
        return [b - s for b, s in zip(base, self.seen10)]

    def unseen_matrix(self):
        m = np.full((13, 4), self.decks, dtype=np.int64)
        for (rid, seat, slot, r, s) in self._cur_seen:
            m[r, s] -= 1
        return m

    def hi_lo_tc(self):
        left = self.total_cards - self._pos            # decks left is read from the discard tray, not from the count
        return self.rc / max(left / 52.0, 0.5) if left > 0 else 0.0

    # ----------------------------------------------------------- legality
    def _dbl_ok(self, h: Hand):
        tot, soft, hard = h.total()
        r = self.rules.double_restriction
        if soft: return r == "any"
        return r == "any" or (r == "9-11" and 9 <= hard <= 11) or (r == "10-11" and 10 <= hard <= 11)

    def _legal(self, h: Hand, nhands: int, first_round: bool):
        acts = ["STAND", "HIT"]
        if h.split_aces and not self.rules.hit_split_aces:
            return ["STAND"]
        if len(h.vals) == 2:
            if self._dbl_ok(h) and (not h.from_split or self.rules.double_after_split):
                acts.append("DOUBLE")
            if h.vals[0] == h.vals[1] and nhands < self.rules.max_split_hands and \
               (h.vals[0] != 1 or not h.from_split or self.rules.resplit_aces):
                acts.append("SPLIT")
            if first_round and not h.from_split and self.rules.surrender == "late":
                acts.append("SURRENDER")
        return acts

    # --------------------------------------------------------------- round
    def play_round(self, bets: list[Bets], policy, other_policy=None, insurance_policy=None,
                   user_seats: set[int] | None = None) -> dict:
        """bets[i].main == 0 means seat i sits out. Returns per-seat results."""
        rules = self.rules
        if self.need_shuffle():
            self._shuffle()
        self.round_id += 1
        rid = self.round_id
        self.events = []
        self._cur_seen = self.events
        self._slot = {}
        active = [i for i, b in enumerate(bets) if b.main > 0 or b.pp > 0 or b.t3 > 0]
        if not active:
            return {"round": rid, "seats": {}, "n_hands": 0}
        user_seats = set(active) if user_seats is None else user_seats
        pol = lambda s: policy if s in user_seats else (other_policy or policy)
        hands: dict[int, list[Hand]] = {i: [] for i in active}
        first = {}
        for i in active:
            c = self._draw(); first[i] = c; self._see(c, rid, i, 0)
        up_c = self._draw(); self._see(up_c, rid, -1, 0)
        for i in active:
            c = self._draw(); self._see(c, rid, i, 1)
            cs = [first[i], c]
            hands[i].append(Hand(cs, [VAL[x >> 2] for x in cs]))
        hole = self._draw()
        up = VAL[up_c >> 2]
        res = {i: {"main": 0.0, "pp": 0.0, "t3": 0.0, "ins": 0.0} for i in active}

        # side bets (from first two cards + dealer upcard)
        for i in active:
            b = bets[i]; h = hands[i][0]
            if b.pp > 0:
                a, c2 = h.cards
                if a >> 2 == c2 >> 2:
                    if a == c2: pay = PP_PAYS["perfect"]
                    elif SUIT_COLOR[a & 3] == SUIT_COLOR[c2 & 3]: pay = PP_PAYS["coloured"]
                    else: pay = PP_PAYS["mixed"]
                    pay = {"perfect": rules.sidebet_pays.perfect_pairs["perfect"],
                           "coloured": rules.sidebet_pays.perfect_pairs["coloured"],
                           "mixed": rules.sidebet_pays.perfect_pairs["mixed"]}[
                        "perfect" if a == c2 else ("coloured" if SUIT_COLOR[a & 3] == SUIT_COLOR[c2 & 3] else "mixed")]
                    res[i]["pp"] = b.pp * pay
                else: res[i]["pp"] = -b.pp
            if b.t3 > 0:
                cat = classify_21p3(h.cards[0], h.cards[1], up_c)
                res[i]["t3"] = b.t3 * rules.sidebet_pays.twentyone_plus_three[cat] if cat != "none" else -b.t3

        hole_v = VAL[hole >> 2]
        dealer_bj = (up == 1 and hole_v == 10) or (up == 10 and hole_v == 1)
        # insurance / even money
        takes_even = set()
        if up == 1 and rules.insurance:
            for i in active:
                if bets[i].main <= 0: continue
                nat = hands[i][0].natural
                ctx = Ctx(self, i, hands[i][0], up, ["INSURANCE"], True, True)
                want = (insurance_policy or policy).insurance(ctx, nat) if hasattr(policy, "insurance") else False
                if nat and want:
                    takes_even.add(i)
                elif want:
                    res[i]["ins"] = 1.0 * bets[i].main if dealer_bj else -0.5 * bets[i].main
                    # insurance bet = 0.5 * main, pays 2:1 => +1.0*main when dealer has BJ
        peek_applies = rules.dealer_peek and (up == 1 or up == 10)
        if peek_applies and dealer_bj:
            self._see(hole, rid, -1, 1)
            for i in active:
                h = hands[i][0]
                if bets[i].main > 0:
                    if i in takes_even: res[i]["main"] = bets[i].main * 1.0
                    else: res[i]["main"] = 0.0 if h.natural else -bets[i].main
            return self._finish(res, bets, hands, active, dealer_bj=True)

        # player turns
        live = False
        for i in active:
            if bets[i].main <= 0:
                continue
            hs = hands[i]
            if hs[0].natural:
                if i in takes_even: res[i]["main"] = bets[i].main * 1.0
                hs[0].done = True
                continue
            k = 0
            first_round = True
            while k < len(hs):
                h = hs[k]
                while not h.done:
                    tot, soft, hard = h.total()
                    if hard > 21 or tot == 21:
                        h.done = True; break
                    legal = self._legal(h, len(hs), first_round and k == 0)
                    ctx = Ctx(self, i, h, up, legal, len(h.vals) == 2 and not h.from_split)
                    a = pol(i).action(ctx)
                    if a not in legal:
                        a = {"DOUBLE": "HIT", "SURRENDER": "HIT", "SPLIT": "STAND"}.get(a, "STAND")
                        if a not in legal: a = "STAND"
                    if a == "STAND": h.done = True
                    elif a == "HIT":
                        c = self._draw(); self._see(c, rid, i, len(h.cards) + 2 * k + 10 * k)
                        h.cards.append(c); h.vals.append(VAL[c >> 2])
                        first_round = False
                    elif a == "DOUBLE":
                        h.stake = 2.0; h.doubled = True
                        c = self._draw(); self._see(c, rid, i, len(h.cards) + 10 * k)
                        h.cards.append(c); h.vals.append(VAL[c >> 2]); h.done = True
                    elif a == "SURRENDER":
                        h.surrendered = True; h.done = True
                    elif a == "SPLIT":
                        c1, c2 = h.cards
                        ace = h.vals[0] == 1
                        n1, n2 = self._draw(), self._draw()
                        self._see(n1, rid, i, 20 + 2 * k); self._see(n2, rid, i, 21 + 2 * k)
                        h.cards = [c1, n1]; h.vals = [VAL[c1 >> 2], VAL[n1 >> 2]]
                        h.from_split = True; h.split_aces = ace
                        nh = Hand([c2, n2], [VAL[c2 >> 2], VAL[n2 >> 2]], from_split=True, split_aces=ace)
                        hs.insert(k + 1, nh)
                        if ace and not rules.hit_split_aces:
                            h.done = True; nh.done = True
                first_round = False
                k += 1
            for h in hs:
                if not h.surrendered and h.total()[2] <= 21: live = True
        # dealer reveals hole
        self._see(hole, rid, -1, 1)
        dv = [up, hole_v]
        def dtot(v):
            hard = sum(v); soft = 1 in v and hard + 10 <= 21
            return (hard + 10 if soft else hard), soft
        if live or True:
            while True:
                t, s = dtot(dv)
                if t > 21: break
                if t > 17 or (t == 17 and not (s and rules.dealer_hits_soft_17)): break
                if not live: break
                c = self._draw(); self._see(c, rid, -1, len(dv))
                dv.append(VAL[c >> 2])
        dt, _ = dtot(dv)
        d_bust = dt > 21
        d_nat = len(dv) == 2 and dt == 21
        enhc_bj = (not rules.dealer_peek) and d_nat
        for i in active:
            b = bets[i].main
            if b <= 0: continue
            tot_res = 0.0
            for h in hands[i]:
                if h.natural and i not in takes_even:
                    tot_res += 0.0 if d_nat else b * rules.blackjack_payout
                    continue
                if h.natural and i in takes_even:
                    tot_res += b; continue
                if h.surrendered: tot_res -= 0.5 * b; continue
                t, _, hard = h.total()
                if hard > 21: tot_res -= b * h.stake; continue
                if enhc_bj:
                    tot_res -= b * (h.stake if not rules.enhc_original_bet_only else 1.0); continue
                if d_bust or t > dt: tot_res += b * h.stake
                elif t < dt: tot_res -= b * h.stake
            res[i]["main"] = tot_res
        return self._finish(res, bets, hands, active, dealer_bj=False)

    def observe_round(self, other_policy) -> None:
        """A round played by another player (we sit out): every visible card still reaches the counter."""
        self.play_round([Bets(1.0)], other_policy)

    def _finish(self, res, bets, hands, active, dealer_bj):
        n_hands = sum(len(hands[i]) for i in active)
        return {"round": self.round_id, "seats": res, "n_hands": n_hands,
                "dealer_bj": dealer_bj, "events": self.events}


# ------------------------------------------------------------------ policies
class BasicPolicy:
    """Pure table lookup (Level 1)."""
    def __init__(self, rules, strategy=None, insurance=False):
        from decision_engine.basic import BasicStrategy
        self.bs = strategy or BasicStrategy(rules)
        self._ins = insurance

    def action(self, ctx: Ctx) -> str:
        L = ctx.legal
        return self.bs.action(ctx.vals, ctx.up, first_decision=len(ctx.vals) == 2,
                              can_split="SPLIT" in L, can_double="DOUBLE" in L,
                              can_surrender="SURRENDER" in L)

    def insurance(self, ctx, nat): return bool(self._ins and nat is None)


class HiLoPolicy(BasicPolicy):
    """Level 2: basic strategy + Hi-Lo index plays + insurance at TC>=3."""
    def __init__(self, rules, strategy=None):
        super().__init__(rules, strategy)
        from decision_engine import deviations
        self.dev = deviations; self.rules = rules

    def action(self, ctx):
        L = ctx.legal
        base = super().action(ctx)
        a, _ = self.dev.apply_deviation(self.rules, ctx.vals, ctx.up, base, ctx.tc, ctx.first,
                                        "SPLIT" in L, "DOUBLE" in L)
        return a

    def insurance(self, ctx, nat):
        return self.dev.take_insurance(ctx.tc) or bool(nat and ctx.tc >= 3)


class CompositionPolicy(BasicPolicy):
    """Level 3 inside the simulator: exact CD-EV on the TRUE unseen composition
    (face-up cards only; the hole card stays unknown)."""
    def __init__(self, rules, depth=3, strategy=None):
        super().__init__(rules, strategy)
        self.depth = depth; self.rules = rules

    def action(self, ctx):
        from decision_engine.ev import evaluate_actions
        L = ctx.legal
        c = ctx.counts10()
        res = evaluate_actions(self.rules, ctx.vals, ctx.up, c, depth=self.depth,
                               can_double="DOUBLE" in L, can_split="SPLIT" in L,
                               can_surrender="SURRENDER" in L)
        return max(res, key=lambda a: a.ev).action

    def insurance(self, ctx, nat):
        from decision_engine.ev import insurance_ev
        return insurance_ev(ctx.counts10()) > 0
