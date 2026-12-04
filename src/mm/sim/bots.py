"""Background participants. Each bot is woken by the simulator and returns its next wake time."""

import math
import random
from typing import Protocol

from mm.core.config import US_PER_S, SimConfig
from mm.core.types import Side


class Venue(Protocol):
    """What a bot may see and do. Bots see the true book and fundamental instantly."""

    rng: random.Random

    def fundamental_at(self, ts: int) -> float: ...
    def mid_at(self, ts: int) -> float | None: ...
    def best(self, side: Side) -> tuple[int | None, int]: ...
    def bot_limit(self, owner: str, order_id: int, side: Side, px: int, qty: int) -> bool: ...
    def bot_market(self, owner: str, order_id: int, side: Side, qty: int) -> None: ...
    def bot_cancel(self, owner: str, order_id: int) -> None: ...


class Bot(Protocol):
    def wake(self, now: int, venue: Venue) -> int: ...


def _poisson_next(now: int, rate_per_s: float, rng: random.Random) -> int:
    return now + max(1, int(rng.expovariate(rate_per_s) * US_PER_S))


class LiquidityProvider:
    """Ladders quotes around a lagged fundamental. The lag is what makes informed flow
    profitable, and anyone quoting near a stale price shares that adverse selection."""

    def __init__(self, cfg: SimConfig) -> None:
        self._cfg = cfg
        self._live: list[int] = []
        self._next_id = 1

    def wake(self, now: int, venue: Venue) -> int:
        cfg = self._cfg
        for order_id in self._live:
            venue.bot_cancel("lp", order_id)
        self._live = []
        center = venue.fundamental_at(now - cfg.lp_lag_us)
        for level in range(cfg.lp_levels):
            offset = cfg.lp_half_spread_ticks + level
            self._post(venue, Side.BUY, math.floor(center) - offset)
            self._post(venue, Side.SELL, math.ceil(center) + offset)
        return now + cfg.lp_refresh_us

    def _post(self, venue: Venue, side: Side, px: int) -> None:
        order_id = self._next_id
        self._next_id += 1
        if venue.bot_limit("lp", order_id, side, px, self._cfg.lp_level_qty):
            self._live.append(order_id)


class _TakerBot:
    def __init__(self, owner: str, rate_per_s: float) -> None:
        self._owner = owner
        self._rate = rate_per_s
        self._next_id = 1

    def _take(self, venue: Venue, side: Side, qty: int) -> None:
        venue.bot_market(self._owner, self._next_id, side, qty)
        self._next_id += 1

    def _next(self, now: int, venue: Venue) -> int:
        return _poisson_next(now, self._rate, venue.rng)


class NoiseTrader(_TakerBot):
    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("noise", cfg.bots.noise_rate)
        self._max_qty = cfg.noise_max_qty

    def wake(self, now: int, venue: Venue) -> int:
        side = venue.rng.choice((Side.BUY, Side.SELL))
        self._take(venue, side, venue.rng.randint(1, self._max_qty))
        return self._next(now, venue)


class InformedTrader(_TakerBot):
    """Knows the current fundamental and takes any quote mispriced by at least the edge."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("informed", cfg.bots.informed_rate)
        self._edge = cfg.informed_edge_ticks
        self._max_qty = cfg.informed_max_qty

    def wake(self, now: int, venue: Venue) -> int:
        value = venue.fundamental_at(now)
        ask_px, ask_qty = venue.best(Side.SELL)
        bid_px, bid_qty = venue.best(Side.BUY)
        if ask_px is not None and value - ask_px >= self._edge:
            self._take(venue, Side.BUY, min(ask_qty, self._max_qty))
        elif bid_px is not None and bid_px - value >= self._edge:
            self._take(venue, Side.SELL, min(bid_qty, self._max_qty))
        return self._next(now, venue)


class MomentumTrader(_TakerBot):
    """Buys after the mid rises by the threshold over the lookback, sells after it falls."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("momentum", cfg.bots.momentum_rate)
        self._lookback = cfg.momentum_lookback_us
        self._threshold = cfg.momentum_threshold_ticks
        self._qty = cfg.momentum_qty

    def wake(self, now: int, venue: Venue) -> int:
        now_mid = venue.mid_at(now)
        past_mid = venue.mid_at(now - self._lookback)
        if now_mid is not None and past_mid is not None:
            move = now_mid - past_mid
            if move >= self._threshold:
                self._take(venue, Side.BUY, self._qty)
            elif move <= -self._threshold:
                self._take(venue, Side.SELL, self._qty)
        return self._next(now, venue)


class Spoofer(_TakerBot):
    """Joins the best price on one side with a large order to skew the visible
    imbalance, then cancels it and trades the other way against quotes that moved."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("spoofer", cfg.bots.spoof_rate)
        self._cfg = cfg
        self._spoof: tuple[int, Side] | None = None

    def wake(self, now: int, venue: Venue) -> int:
        if self._spoof is not None:
            order_id, side = self._spoof
            venue.bot_cancel(self._owner, order_id)
            self._spoof = None
            self._take(venue, side.opposite, self._cfg.spoof_trade_qty)
            return self._next(now, venue)
        side = venue.rng.choice((Side.BUY, Side.SELL))
        px, _ = venue.best(side)
        if px is None:
            return self._next(now, venue)
        order_id = self._next_id
        self._next_id += 1
        if venue.bot_limit(self._owner, order_id, side, px, self._cfg.spoof_qty):
            self._spoof = (order_id, side)
            return now + self._cfg.spoof_hold_us
        return self._next(now, venue)


def build_bots(cfg: SimConfig) -> list[Bot]:
    bots: list[Bot] = [LiquidityProvider(cfg)]
    mix = cfg.bots
    if mix.noise_rate > 0:
        bots.append(NoiseTrader(cfg))
    if mix.informed_rate > 0:
        bots.append(InformedTrader(cfg))
    if mix.momentum_rate > 0:
        bots.append(MomentumTrader(cfg))
    if mix.spoof_rate > 0:
        bots.append(Spoofer(cfg))
    return bots
