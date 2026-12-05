from collections import deque
from dataclasses import dataclass

from adversarial_agent.core.events import Fill
from adversarial_agent.core.types import Side


@dataclass(frozen=True)
class _PendingMarkout:
    ts: int
    side: Side
    px: int
    qty: int


class MarkoutTracker:
    """Per-side markout of our fills: side.sign * (mid after horizon - fill price), in ticks.
    Negative means the counterparty was informed and we were adversely selected."""

    def __init__(self, horizon_us: int, halflife_fills: float) -> None:
        self._horizon_us = horizon_us
        self._alpha = 1 - 0.5 ** (1 / halflife_fills)
        self._pending: deque[_PendingMarkout] = deque()
        self.ewma: dict[Side, float] = {Side.BUY: 0.0, Side.SELL: 0.0}
        self.total_ticks_lots = 0.0
        self.total_lots = 0

    def on_fill(self, fill: Fill) -> None:
        self._pending.append(_PendingMarkout(fill.ts, fill.side, fill.px, fill.qty))

    def on_mid(self, now: int, mid: float) -> None:
        while self._pending and self._pending[0].ts + self._horizon_us <= now:
            done = self._pending.popleft()
            markout = done.side.sign * (mid - done.px)
            self.ewma[done.side] += self._alpha * (markout - self.ewma[done.side])
            self.total_ticks_lots += markout * done.qty
            self.total_lots += done.qty

    @property
    def mean_per_lot(self) -> float | None:
        return self.total_ticks_lots / self.total_lots if self.total_lots else None
