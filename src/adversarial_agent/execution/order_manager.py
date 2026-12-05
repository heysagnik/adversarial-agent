"""Turns the quotes the strategy wants into cancels and placements."""

from adversarial_agent.book.own_orders import OrderState, OwnOrders
from adversarial_agent.core.actions import Action, Cancel, PlaceLimit
from adversarial_agent.core.config import RiskConfig
from adversarial_agent.core.types import Side
from adversarial_agent.strategy.quoter import Quote, QuotePair


class OrderManager:
    """Owns order ids and reconciliation. A resting order that already matches the wanted
    price is left alone so it keeps its queue place; anything else is cancelled and
    replaced, sized to the room left under the position limit."""

    def __init__(self, orders: OwnOrders, risk: RiskConfig, requote_tolerance_ticks: int = 0) -> None:
        self._orders = orders
        self._risk = risk
        self._tolerance = requote_tolerance_ticks
        self._next_order_id = 1

    def cancel_all(self) -> list[Action]:
        return [Cancel(o.order_id) for o in self._orders.all() if o.state is not OrderState.PENDING_CANCEL]

    def reconcile(self, wanted: QuotePair, position: int) -> list[Action]:
        return self._side(Side.BUY, wanted.bid, position) + self._side(Side.SELL, wanted.ask, position)

    def _side(self, side: Side, desired: Quote | None, position: int) -> list[Action]:
        active = [o for o in self._orders.on_side(side) if o.state is not OrderState.PENDING_CANCEL]
        if desired is not None and len(active) == 1 and self._close_enough(side, active[0].px, desired.px):
            return []
        actions: list[Action] = [Cancel(o.order_id) for o in active]
        desired = self._fit_to_limit(side, desired, position)
        if desired is not None:
            actions.append(PlaceLimit(self._next_order_id, side, desired.px, desired.qty))
            self._next_order_id += 1
        return actions

    def _close_enough(self, side: Side, resting_px: int, desired_px: int) -> bool:
        """Equal, or less aggressive than wanted by at most the tolerance. Less aggressive
        means a lower bid or a higher ask: it trades less often, never at a worse price."""
        behind = side.sign * (desired_px - resting_px)
        return 0 <= behind <= self._tolerance

    def _fit_to_limit(self, side: Side, desired: Quote | None, position: int) -> Quote | None:
        """Orders about to be cancelled still count, because they can fill until the
        cancel is acknowledged."""
        if desired is None:
            return None
        risk = self._risk
        if side is Side.BUY:
            room = risk.position_limit - self._orders.worst_case_long(position)
        else:
            room = risk.position_limit + self._orders.worst_case_short(position)
        qty = min(desired.qty, room, risk.max_order_qty)
        return Quote(desired.px, qty) if qty >= risk.min_order_qty else None
