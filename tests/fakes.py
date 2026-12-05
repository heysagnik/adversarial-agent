"""Stand-ins for the simulator's venue, so a single bot can be tested in isolation."""

import random

from adversarial_agent.core.config import Regime
from adversarial_agent.core.types import Side


class FakeVenue:
    """Just enough of the venue for one bot, recording what it sends."""

    def __init__(self, value: float, mid: float, best: dict[Side, int], agent_orders=()) -> None:
        self.rng = random.Random(0)
        self.value = value
        self.mid = mid
        self._best = best
        self._agent_orders = list(agent_orders)
        self.iocs: list[tuple[Side, int, int]] = []
        self.markets: list[tuple[Side, int]] = []

    def fundamental_at(self, ts: int) -> float:
        return self.value

    def regime_at(self, ts: int) -> Regime:
        return Regime("steady")

    def orders_of(self, owner: str):
        return self._agent_orders

    def mid_at(self, ts: int) -> float:
        return self.mid

    def best(self, side: Side):
        return self._best[side], 10

    def bot_limit(self, owner, order_id, side, px, qty) -> bool:
        return True

    def bot_cancel(self, owner, order_id) -> None:
        pass

    def bot_market(self, owner, order_id, side, qty) -> float:
        self.markets.append((side, qty))
        return float(self._best[side.opposite])

    def bot_ioc(self, owner, order_id, side, px, qty) -> None:
        self.iocs.append((side, px, qty))



class RestingVenue(FakeVenue):
    """A fake venue that remembers resting orders, for the quoting bots."""

    def __init__(self, value: float, position: int = 0) -> None:
        super().__init__(value, value, {Side.BUY: None, Side.SELL: None})
        self.position = position
        self.resting: dict[int, tuple[Side, int, int]] = {}
        self.cancels = 0

    def position_of(self, owner: str) -> int:
        return self.position

    def orders_of(self, owner: str):
        return list(self.resting.values())

    def bot_limit(self, owner, order_id, side, px, qty) -> bool:
        self.resting[order_id] = (side, px, qty)
        return True

    def bot_cancel(self, owner, order_id) -> None:
        self.cancels += 1
        self.resting.pop(order_id, None)
