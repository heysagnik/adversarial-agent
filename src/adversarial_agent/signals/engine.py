"""Every market estimate the agent quotes from, updated from events and read as one snapshot."""

from collections.abc import Callable
from dataclasses import dataclass

from adversarial_agent.core.config import StrategyConfig
from adversarial_agent.core.events import BookUpdate, Fill, Trade
from adversarial_agent.core.types import Side
from adversarial_agent.signals.drift import Drift, RateEstimator
from adversarial_agent.signals.fair import depth_fair, external_top, fair_price
from adversarial_agent.signals.flow import FlowImbalance
from adversarial_agent.signals.markouts import MarkoutTracker
from adversarial_agent.signals.volatility import EwmaVolatility
from adversarial_agent.strategy.toxicity import SideToxicity, SideWidening, danger, fill_guard, side_toxicity


@dataclass(frozen=True)
class Signals:
    """What the agent believes about the market at one instant."""

    fair: float
    mid: float
    fair_ts: int
    variance_per_s: float
    toxicity: SideToxicity
    guard: SideWidening
    horizon_s: float
    ext_bid: int | None
    ext_ask: int | None


class SignalEngine:
    """Fair price, volatility, markouts, trade flow and the fill guard.

    Only liquidity that is not ours is used: if our order is alone at the top of a side,
    the book says nothing about where others would trade, and pricing off our own quote
    feeds back into itself (the quote moves the mid, the mid moves the quote)."""

    def __init__(self, cfg: StrategyConfig, own_qty_at: Callable[[Side, int | None], int]) -> None:
        self._cfg = cfg
        self._own_qty_at = own_qty_at
        self.volatility = EwmaVolatility(cfg.vol_halflife_s, cfg.initial_vol_ticks_per_sqrt_s)
        self.markouts = MarkoutTracker(cfg.markout_horizon_us, cfg.markout_halflife_fills)
        self.flow = FlowImbalance(cfg.flow_halflife_s)
        self.fast_volatility = (
            EwmaVolatility(cfg.fast_vol_halflife_s, cfg.initial_vol_ticks_per_sqrt_s) if cfg.fast_vol_halflife_s > 0 else None
        )
        self.drift = Drift(cfg.danger_halflife_s)
        self.fill_rate = RateEstimator(cfg.fill_rate_halflife_s)
        self._last_fill_ts: dict[Side, int | None] = {Side.BUY: None, Side.SELL: None}
        self._fair: float | None = None
        self._mid: float | None = None
        self.fair_ts: int | None = None
        self._ext_bid: int | None = None
        self._ext_ask: int | None = None

    def on_book(self, top: BookUpdate, now: int) -> None:
        self._ext_bid = self._best_external(Side.BUY, top.bid_px, top.bid_qty, top.bid_depth)
        self._ext_ask = self._best_external(Side.SELL, top.ask_px, top.ask_qty, top.ask_depth)
        priced = self._price(top)
        if priced is None:
            return
        self._fair, mid = priced
        self._mid = mid
        self.drift.update(now, self._fair)
        self.fair_ts = now
        self.volatility.update(now, mid)
        if self.fast_volatility is not None:
            self.fast_volatility.update(now, mid)
        self.markouts.on_mid(now, mid)

    def _best_external(self, side: Side, px: int | None, qty: int, depth: tuple[tuple[int, int], ...]) -> int | None:
        """Best price someone other than us is showing, if the book reveals it."""
        levels = depth or (((px, qty),) if px is not None else ())
        for level_px, level_qty in levels:
            if level_qty - self._own_qty_at(side, level_px) > 0:
                return level_px
        return None

    def _price(self, top: BookUpdate) -> tuple[float, float] | None:
        cfg = self._cfg
        if cfg.depth_levels > 1 and top.bid_depth and top.ask_depth:
            return depth_fair(top, self._own_qty_at, cfg.depth_levels, cfg.depth_decay, cfg.fair_imbalance_weight)
        external = external_top(top, self._own_qty_at(Side.BUY, top.bid_px), self._own_qty_at(Side.SELL, top.ask_px))
        if external is None or external.bid_px is None or external.ask_px is None:
            return None
        return fair_price(external, cfg.fair_imbalance_weight), (external.bid_px + external.ask_px) / 2

    def on_trade(self, trade: Trade) -> None:
        self.flow.on_trade(trade)

    def on_own_fill(self, fill: Fill, now: int) -> None:
        self.markouts.on_fill(fill)
        self._last_fill_ts[fill.side] = now
        self.fill_rate.add(now)

    def is_stale(self, now: int, stale_after_us: int) -> bool:
        return self.fair_ts is None or now - self.fair_ts > stale_after_us

    def snapshot(self, now: int) -> Signals | None:
        if self._fair is None or self._mid is None or self.fair_ts is None:
            return None
        cfg = self._cfg
        markout_tox = side_toxicity(self.markouts.ewma, self.flow.value, cfg)
        danger_widen, danger_pull = danger(self.drift.value_at(now), cfg)
        guard = fill_guard(self._last_fill_ts, now, cfg)
        return Signals(
            fair=self._fair + cfg.fair_flow_ticks * self.flow.value,
            mid=self._mid,
            fair_ts=self.fair_ts,
            variance_per_s=self._variance(),
            toxicity=SideToxicity(max(markout_tox.bid, danger_pull.bid), max(markout_tox.ask, danger_pull.ask)),
            guard=SideWidening(guard.bid + danger_widen.bid, guard.ask + danger_widen.ask),
            horizon_s=self._horizon(now),
            ext_bid=self._ext_bid,
            ext_ask=self._ext_ask,
        )

    def _variance(self) -> float:
        slow = self.volatility.variance_per_s
        return slow if self.fast_volatility is None else max(slow, self.fast_volatility.variance_per_s)

    def _horizon(self, now: int) -> float:
        """Time we expect to need to trade out of inventory: horizon_fills fills at our
        measured fill rate. Few fills means inventory is held longer, so it is riskier."""
        cfg = self._cfg
        if cfg.horizon_fills <= 0:
            return cfg.horizon_s
        rate = self.fill_rate.rate_per_s(now)
        if rate <= 0:
            return cfg.horizon_max_s
        return min(cfg.horizon_max_s, max(cfg.horizon_min_s, cfg.horizon_fills / rate))
