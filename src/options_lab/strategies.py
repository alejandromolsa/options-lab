"""Each strategy says which option legs to open when none are open.

quantity is in contracts: positive buys, negative sells.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Leg:
    kind: str
    strike: float
    quantity: int


@dataclass(frozen=True)
class Strategy:
    name: str
    holds_shares: bool
    # (kind, strike as a multiple of spot, contracts per unit)
    template: tuple

    def legs(self, spot, units):
        return [Leg(k, round(spot * m, 2), q * units) for k, m, q in self.template]


STRATEGIES = {s.name: s for s in (
    Strategy("covered-call", True, (("call", 1.05, -1),)),
    Strategy("cash-secured-put", False, (("put", 0.95, -1),)),
    Strategy("protective-put", True, (("put", 0.95, 1),)),
    Strategy("collar", True, (("put", 0.95, 1), ("call", 1.05, -1))),
)}
