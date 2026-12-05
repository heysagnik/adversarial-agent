import math

from adversarial_agent.core.config import US_PER_S
from adversarial_agent.core.events import Trade
from adversarial_agent.core.types import Side


class FlowImbalance:
    """Time-decayed aggressor imbalance in [-1, 1]; positive means buyers are lifting offers."""

    def __init__(self, halflife_s: float) -> None:
        self._tau_s = halflife_s / math.log(2)
        self._volume = {Side.BUY: 0.0, Side.SELL: 0.0}
        self._last_ts: int | None = None

    def on_trade(self, trade: Trade) -> None:
        self._decay_to(trade.ts)
        self._volume[trade.aggressor] += trade.qty

    def _decay_to(self, ts: int) -> None:
        if self._last_ts is not None and ts > self._last_ts:
            factor = math.exp(-(ts - self._last_ts) / US_PER_S / self._tau_s)
            for side in self._volume:
                self._volume[side] *= factor
        if self._last_ts is None or ts > self._last_ts:
            self._last_ts = ts

    @property
    def value(self) -> float:
        total = self._volume[Side.BUY] + self._volume[Side.SELL]
        if total == 0:
            return 0.0
        return (self._volume[Side.BUY] - self._volume[Side.SELL]) / total
