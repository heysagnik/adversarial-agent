"""Single-instrument limit order book with price-time priority."""

import bisect
from collections import Counter, deque
from dataclasses import dataclass

from adversarial_agent.core.config import FeeConfig
from adversarial_agent.core.types import Side


@dataclass
class RestingOrder:
    owner: str
    order_id: int
    side: Side
    px: int
    remaining: int


@dataclass(frozen=True)
class Execution:
    """One participant's side of a match."""

    owner: str
    order_id: int
    fill_id: int
    side: Side
    px: int
    qty: int
    fee: int


@dataclass(frozen=True)
class TradePrint:
    px: int
    qty: int
    aggressor: Side


@dataclass(frozen=True)
class MatchResult:
    accepted: bool
    reason: str = ""
    executions: tuple[Execution, ...] = ()
    trades: tuple[TradePrint, ...] = ()


@dataclass(frozen=True)
class Top:
    bid_px: int | None
    bid_qty: int
    ask_px: int | None
    ask_qty: int


class Exchange:
    def __init__(self, fees: FeeConfig) -> None:
        self._fees = fees
        self._levels: dict[Side, dict[int, deque[RestingOrder]]] = {Side.BUY: {}, Side.SELL: {}}
        self._prices: dict[Side, list[int]] = {Side.BUY: [], Side.SELL: []}
        self._index: dict[tuple[str, int], RestingOrder] = {}
        self._next_fill_id = 1
        self.positions: Counter[str] = Counter()
        self.cash: Counter[str] = Counter()

    def best(self, side: Side) -> tuple[int | None, int]:
        prices = self._prices[side]
        if not prices:
            return None, 0
        px = prices[-1] if side is Side.BUY else prices[0]
        return px, sum(o.remaining for o in self._levels[side][px])

    def depth(self, side: Side, levels: int) -> tuple[tuple[int, int], ...]:
        """(price, qty) for the best `levels` prices of a side, best first."""
        prices = self._prices[side]
        best_first = reversed(prices) if side is Side.BUY else iter(prices)
        out = []
        for px in best_first:
            if len(out) == levels:
                break
            out.append((px, sum(o.remaining for o in self._levels[side][px])))
        return tuple(out)

    def top(self) -> Top:
        bid_px, bid_qty = self.best(Side.BUY)
        ask_px, ask_qty = self.best(Side.SELL)
        return Top(bid_px, bid_qty, ask_px, ask_qty)

    def resting(self, owner: str) -> list[RestingOrder]:
        return [o for (who, _), o in self._index.items() if who == owner]

    def submit_limit(self, owner: str, order_id: int, side: Side, px: int, qty: int, post_only: bool) -> MatchResult:
        if qty <= 0 or px <= 0:
            return MatchResult(False, "invalid")
        if (owner, order_id) in self._index:
            return MatchResult(False, "duplicate_order_id")
        if post_only and self._crosses(side, px):
            return MatchResult(False, "would_take")
        executions, trades, left = self._match(owner, order_id, side, qty, px)
        if left > 0:
            self._rest(RestingOrder(owner, order_id, side, px, left))
        return MatchResult(True, "", tuple(executions), tuple(trades))

    def submit_market(self, owner: str, order_id: int, side: Side, qty: int) -> MatchResult:
        """Unfilled quantity is discarded (immediate-or-cancel)."""
        if qty <= 0:
            return MatchResult(False, "invalid")
        executions, trades, _ = self._match(owner, order_id, side, qty, None)
        return MatchResult(True, "", tuple(executions), tuple(trades))

    def cancel(self, owner: str, order_id: int) -> bool:
        order = self._index.pop((owner, order_id), None)
        if order is None:
            return False
        queue = self._levels[order.side][order.px]
        queue.remove(order)
        if not queue:
            self._drop_level(order.side, order.px)
        return True

    def liquidation_cash(self, position: int, penalty_ticks: int) -> int:
        """Cash from closing `position` against the current book at taker fees, without
        changing the book. Quantity beyond visible depth is priced `penalty_ticks` past
        the last level reached, or past the opposite best price if that side is empty."""
        if position == 0:
            return 0
        side = Side.BUY if position > 0 else Side.SELL
        prices = self._prices[side]
        ordered = reversed(prices) if side is Side.BUY else iter(prices)
        need = abs(position)
        notional = 0
        last_px: int | None = None
        for px in ordered:
            take = min(need, sum(o.remaining for o in self._levels[side][px]))
            notional += px * take
            need -= take
            last_px = px
            if need == 0:
                break
        if need > 0:
            if last_px is None:
                opposite_px, _ = self.best(side.opposite)
                if opposite_px is None:
                    raise ValueError("cannot value a position against an empty book")
                last_px = opposite_px
            notional += (last_px - side.sign * penalty_ticks) * need
        fee = self._fees.fee(notional, 1, is_maker=False)
        # A long sells (receives notional); a short buys (pays notional).
        return side.sign * notional - fee

    def _crosses(self, side: Side, px: int) -> bool:
        opposite_px, _ = self.best(side.opposite)
        if opposite_px is None:
            return False
        return px >= opposite_px if side is Side.BUY else px <= opposite_px

    def _match(
        self, owner: str, order_id: int, side: Side, qty: int, limit_px: int | None
    ) -> tuple[list[Execution], list[TradePrint], int]:
        executions: list[Execution] = []
        trades: list[TradePrint] = []
        book_side = side.opposite
        while qty > 0:
            px, _ = self.best(book_side)
            if px is None or (limit_px is not None and not self._crosses(side, limit_px)):
                break
            queue = self._levels[book_side][px]
            maker = queue[0]
            size = min(qty, maker.remaining)
            executions.append(self._execute(maker.owner, maker.order_id, book_side, px, size, is_maker=True))
            executions.append(self._execute(owner, order_id, side, px, size, is_maker=False))
            trades.append(TradePrint(px, size, side))
            qty -= size
            maker.remaining -= size
            if maker.remaining == 0:
                queue.popleft()
                del self._index[(maker.owner, maker.order_id)]
                if not queue:
                    self._drop_level(book_side, px)
        return executions, trades, qty

    def _execute(self, owner: str, order_id: int, side: Side, px: int, qty: int, is_maker: bool) -> Execution:
        fee = self._fees.fee(px, qty, is_maker)
        self.positions[owner] += side.sign * qty
        self.cash[owner] -= side.sign * px * qty + fee
        execution = Execution(owner, order_id, self._next_fill_id, side, px, qty, fee)
        self._next_fill_id += 1
        return execution

    def _rest(self, order: RestingOrder) -> None:
        levels = self._levels[order.side]
        if order.px not in levels:
            levels[order.px] = deque()
            bisect.insort(self._prices[order.side], order.px)
        levels[order.px].append(order)
        self._index[(order.owner, order.order_id)] = order

    def _drop_level(self, side: Side, px: int) -> None:
        del self._levels[side][px]
        prices = self._prices[side]
        prices.pop(bisect.bisect_left(prices, px))
