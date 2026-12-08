"""Rule profiles (independent, serialisable configuration)."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, model_validator


class SideBetPay(BaseModel):
    """Net payouts 'N:1' (profit per unit staked)."""
    perfect_pairs: dict[str, float] = {"mixed": 6, "coloured": 12, "perfect": 25}
    twentyone_plus_three: dict[str, float] = {
        "flush": 5, "straight": 10, "three_of_a_kind": 30,
        "straight_flush": 40, "suited_trips": 100}


class RuleProfile(BaseModel):
    name: str = "8D-S17-DAS-3:2"
    decks: int = Field(8, ge=1, le=12)
    blackjack_payout: float = 1.5            # 3:2 -> 1.5 ; 6:5 -> 1.2
    dealer_hits_soft_17: bool = False
    double_after_split: bool = True
    double_restriction: Literal["any", "9-11", "10-11"] = "any"
    max_split_hands: int = Field(4, ge=2, le=8)   # total hands after resplits
    resplit_aces: bool = False
    hit_split_aces: bool = False            # False: one card only on split aces
    surrender: Literal["none", "late"] = "none"
    insurance: bool = True
    even_money: bool = True
    european_no_hole_card: bool = False
    enhc_original_bet_only: bool = False    # ENHC: dealer BJ only takes original bet
    dealer_peek: bool = True                # ignored (forced False) when ENHC
    deal_order: Literal["round_robin_dealer_last"] = "round_robin_dealer_last"
    max_seats: int = Field(7, ge=1, le=7)
    penetration: float = Field(0.5, gt=0.05, lt=0.99)
    shoe_change_hint_cards: int | None = None   # defaults to decks*52*penetration
    sidebet_pays: SideBetPay = SideBetPay()
    notes: str = "Profil de reference configurable. Hypothese, non verifiee en ligne."

    @model_validator(mode="after")
    def _consistency(self):
        if self.european_no_hole_card:
            self.dealer_peek = False
        if self.surrender == "late" and self.european_no_hole_card:
            raise ValueError("late surrender is not offered in ENHC profiles")
        return self

    @property
    def cut_hint_cards(self) -> int:
        return self.shoe_change_hint_cards or round(self.decks * 52 * self.penetration)

    def key(self) -> str:
        return self.model_dump_json()


PRESETS = {
    "8D-S17-DAS-3:2": RuleProfile(),
    "8D-H17-DAS-3:2": RuleProfile(name="8D-H17-DAS-3:2", dealer_hits_soft_17=True),
    "8D-S17-DAS-6:5": RuleProfile(name="8D-S17-DAS-6:5", blackjack_payout=1.2),
    "6D-S17-DAS-LS-3:2": RuleProfile(name="6D-S17-DAS-LS-3:2", decks=6, surrender="late"),
    "8D-S17-ENHC": RuleProfile(name="8D-S17-ENHC", european_no_hole_card=True),
}


def load_profile(name_or_path: str) -> RuleProfile:
    if name_or_path in PRESETS:
        return PRESETS[name_or_path]
    return RuleProfile.model_validate_json(Path(name_or_path).read_text())


def export_presets(directory: str | Path) -> None:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    for k, p in PRESETS.items():
        (d / (k.replace(":", "-") + ".json")).write_text(p.model_dump_json(indent=2))


if __name__ == "__main__":
    export_presets(Path(__file__).parent / "presets")
