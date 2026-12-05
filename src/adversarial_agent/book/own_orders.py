"""The agent's view of its own orders, used for worst-case exposure and fill validation."""

from dataclasses import dataclass
from enum import Enum

from adversarial_agent.core.actions import PlaceLimit
from adversarial_agent.core.events import Fill
from adversarial_agent.core.types import Side


class OrderState(Enum):
    PENDING_NEW = "pending_new"
    LIVE = "live"
    PENDING_CANCEL = "pending_cancel"


class FillOutcome(Enum):
    APPLIED = "applied"
    DUPLICATE = "duplicate"
    UNKNOWN_ORDER = "unknown_order"
    OVERFILL = "overfill"
    MISMATCH = "mismatch"


@dataclass
class OwnOrder:
    order_id: int
    side: Side
    px: int
    qty: int
    filled: int = 0
    state: OrderState = OrderState.PENDING_NEW

    @property
    def remaining(self) -> int:
        return self.qty - self.filled


class OwnOrders:
    def __init__(self) -> None:
        self._orders: dict[int, OwnOrder] = {}
        self._seen_fill_ids: set[int] = set()

    def __contains__(self, order_id: int) -> bool:
        return order_id in self._orders

    def get(self, order_id: int) -> OwnOrder | None:
        return self._orders.get(order_id)

    def all(self) -> list[OwnOrder]:
        return list(self._orders.values())

    def on_side(self, side: Side) -> list[OwnOrder]:
        return [o for o in self._orders.values() if o.side is side]

    def add_pending(self, action: PlaceLimit) -> None:
        if action.order_id in self._orders:
            raise ValueError(f"duplicate order id {action.order_id}")
        self._orders[action.order_id] = OwnOrder(action.order_id, action.side, action.px, action.qty)

    def mark_cancel_sent(self, order_id: int) -> None:
        self._orders[order_id].state = OrderState.PENDING_CANCEL

    def on_place_ack(self, order_id: int) -> None:
        order = self._orders.get(order_id)
        if order is not None and order.state is OrderState.PENDING_NEW:
            order.state = OrderState.LIVE

    def remove(self, order_id: int) -> None:
        """Called on cancel ack, place reject or cancel reject. In every case the
        exchange no longer holds the order, so it stops counting toward exposure."""
        self._orders.pop(order_id, None)

    def apply_fill(self, fill: Fill) -> FillOutcome:
        if fill.fill_id in self._seen_fill_ids:
            return FillOutcome.DUPLICATE
        order = self._orders.get(fill.order_id)
        if order is None:
            return FillOutcome.UNKNOWN_ORDER
        if fill.side is not order.side or fill.qty <= 0:
            return FillOutcome.MISMATCH
        if fill.qty > order.remaining:
            return FillOutcome.OVERFILL
        self._seen_fill_ids.add(fill.fill_id)
        order.filled += fill.qty
        if order.remaining == 0:
            del self._orders[order.order_id]
        return FillOutcome.APPLIED

    def open_qty(self, side: Side) -> int:
        """Remaining quantity of every order that could still fill, pending cancels included."""
        return sum(o.remaining for o in self._orders.values() if o.side is side)

    def resting_qty_at(self, side: Side, px: int | None) -> int:
        """Upper bound on our displayed quantity at a price: pending orders count too,
        since an acknowledgement may still be in flight."""
        return sum(o.remaining for o in self._orders.values() if o.side is side and o.px == px)

    def worst_case_long(self, position: int) -> int:
        return position + self.open_qty(Side.BUY)

    def worst_case_short(self, position: int) -> int:
        return position - self.open_qty(Side.SELL)
