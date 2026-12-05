"""The only path by which an action leaves the agent."""

from collections import Counter

from adversarial_agent.book.market import MarketView
from adversarial_agent.book.own_orders import OrderState, OwnOrders
from adversarial_agent.core.actions import Action, Cancel, PlaceLimit
from adversarial_agent.core.config import RiskConfig
from adversarial_agent.core.types import Side


class RiskGate:
    def __init__(self, config: RiskConfig) -> None:
        self._config = config
        self.rejections: Counter[str] = Counter()

    def release(
        self,
        actions: list[Action],
        orders: OwnOrders,
        position: int,
        market: MarketView,
        halted: bool,
    ) -> list[Action]:
        """Returns the approved actions in order and records each in `orders`
        immediately, so later actions in the same batch see the exposure it adds."""
        released: list[Action] = []
        for action in actions:
            reason = self._check(action, orders, position, market, halted)
            if reason is not None:
                self.rejections[reason] += 1
                continue
            if isinstance(action, PlaceLimit):
                orders.add_pending(action)
            else:
                orders.mark_cancel_sent(action.order_id)
            released.append(action)
        return released

    def _check(
        self,
        action: Action,
        orders: OwnOrders,
        position: int,
        market: MarketView,
        halted: bool,
    ) -> str | None:
        if isinstance(action, Cancel):
            order = orders.get(action.order_id)
            if order is None:
                return "cancel_unknown"
            if order.state is OrderState.PENDING_CANCEL:
                return "cancel_duplicate"
            return None
        return self._check_place(action, orders, position, market, halted)

    def _check_place(
        self,
        action: PlaceLimit,
        orders: OwnOrders,
        position: int,
        market: MarketView,
        halted: bool,
    ) -> str | None:
        cfg = self._config
        if halted:
            return "halted"
        if action.order_id in orders:
            return "duplicate_order_id"
        if not cfg.min_order_qty <= action.qty <= cfg.max_order_qty:
            return "qty_out_of_range"
        if action.px <= 0:
            return "bad_price"
        if action.side is Side.BUY:
            if orders.worst_case_long(position) + action.qty > cfg.position_limit:
                return "position_limit"
            own_asks = [o.px for o in orders.on_side(Side.SELL)]
            if own_asks and action.px >= min(own_asks):
                return "self_cross"
            if market.best_ask is not None and action.px >= market.best_ask:
                return "would_take"
        else:
            if orders.worst_case_short(position) - action.qty < -cfg.position_limit:
                return "position_limit"
            own_bids = [o.px for o in orders.on_side(Side.BUY)]
            if own_bids and action.px <= max(own_bids):
                return "self_cross"
            if market.best_bid is not None and action.px <= market.best_bid:
                return "would_take"
        return None
