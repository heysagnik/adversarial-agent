"""Background participants. Each bot is woken by the simulator and returns its next wake time."""

import math
import random
from typing import Protocol

from adversarial_agent.core.config import US_PER_S, Regime, SimConfig
from adversarial_agent.core.types import Side


class Venue(Protocol):
    """What a bot may see and do. Bots see the true book and fundamental instantly."""

    rng: random.Random

    def fundamental_at(self, ts: int) -> float: ...
    def regime_at(self, ts: int) -> Regime: ...
    def position_of(self, owner: str) -> int: ...
    def orders_of(self, owner: str) -> list[tuple[Side, int, int]]: ...
    def mid_at(self, ts: int) -> float | None: ...
    def best(self, side: Side) -> tuple[int | None, int]: ...
    def bot_limit(self, owner: str, order_id: int, side: Side, px: int, qty: int) -> bool: ...
    def bot_market(self, owner: str, order_id: int, side: Side, qty: int) -> float | None: ...
    def bot_ioc(self, owner: str, order_id: int, side: Side, px: int, qty: int) -> None: ...
    def bot_cancel(self, owner: str, order_id: int) -> None: ...


class Bot(Protocol):
    def wake(self, now: int, venue: Venue) -> int: ...


def _poisson_next(now: int, rate_per_s: float, rng: random.Random) -> int:
    return now + max(1, int(rng.expovariate(rate_per_s) * US_PER_S))


class _QuotingBot:
    """Keeps a set of resting orders matching a target set of (side, price) levels.
    An order whose level is still wanted is left alone, so it keeps its queue place,
    as a real participant's does; only changed levels are cancelled and re-posted."""

    def __init__(self, owner: str) -> None:
        self._owner = owner
        self._live: dict[tuple[Side, int], int] = {}
        self._next_id = 1

    def _sync(self, venue: Venue, target: dict[tuple[Side, int], int]) -> None:
        resting = {(side, px) for side, px, _ in venue.orders_of(self._owner)}
        for level, order_id in list(self._live.items()):
            if level not in resting:
                del self._live[level]
            elif level not in target:
                venue.bot_cancel(self._owner, order_id)
                del self._live[level]
        for (side, px), qty in target.items():
            if (side, px) in self._live:
                continue
            order_id = self._next_id
            self._next_id += 1
            if venue.bot_limit(self._owner, order_id, side, px, qty):
                self._live[(side, px)] = order_id


class LiquidityProvider(_QuotingBot):
    """Ladders quotes around a lagged fundamental. The lag is what makes informed flow
    profitable, and anyone quoting near a stale price shares that adverse selection."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("lp")
        self._cfg = cfg

    def wake(self, now: int, venue: Venue) -> int:
        cfg = self._cfg
        center = venue.fundamental_at(now - cfg.lp_lag_us)
        target: dict[tuple[Side, int], int] = {}
        for level in range(cfg.lp_levels):
            offset = cfg.lp_half_spread_ticks + level
            for side, px in ((Side.BUY, math.floor(center) - offset), (Side.SELL, math.ceil(center) + offset)):
                low = max(1, cfg.lp_level_qty - cfg.lp_qty_jitter)
                target[(side, px)] = venue.rng.randint(low, cfg.lp_level_qty + cfg.lp_qty_jitter)
        self._sync(venue, target)
        return now + cfg.lp_refresh_us


class CompetingMarketMaker(_QuotingBot):
    """A rival market maker: one tight quote a side around a less stale value than the
    liquidity provider's, skewed against its own inventory and capped at a position
    limit. It competes with the agent for the uninformed flow and for queue position."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("competitor")
        self._cfg = cfg

    def wake(self, now: int, venue: Venue) -> int:
        cfg = self._cfg
        position = venue.position_of(self._owner)
        center = venue.fundamental_at(now - cfg.competitor_lag_us) - position * cfg.competitor_skew_ticks_per_lot
        target: dict[tuple[Side, int], int] = {}
        if position < cfg.competitor_max_position:
            target[(Side.BUY, math.floor(center) - cfg.competitor_half_spread_ticks)] = cfg.competitor_qty
        if position > -cfg.competitor_max_position:
            target[(Side.SELL, math.ceil(center) + cfg.competitor_half_spread_ticks)] = cfg.competitor_qty
        self._sync(venue, target)
        return now + cfg.competitor_refresh_us


class _TakerBot:
    def __init__(self, owner: str, rate_per_s: float) -> None:
        self._owner = owner
        self._rate = rate_per_s
        self._next_id = 1

    def _take(self, venue: Venue, side: Side, qty: int) -> float | None:
        """Market order; returns the average fill price, or None if nothing traded."""
        avg_px = venue.bot_market(self._owner, self._next_id, side, qty)
        self._next_id += 1
        return avg_px

    def _next(self, now: int, venue: Venue, multiplier: float = 1.0) -> int:
        return _poisson_next(now, self._rate * multiplier, venue.rng)


class NoiseTrader(_TakerBot):
    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("noise", cfg.bots.noise_rate)
        self._max_qty = cfg.noise_max_qty

    def wake(self, now: int, venue: Venue) -> int:
        side = venue.rng.choice((Side.BUY, Side.SELL))
        self._take(venue, side, venue.rng.randint(1, self._max_qty))
        return self._next(now, venue, venue.regime_at(now).noise_multiplier)


class InformedTrader(_TakerBot):
    """Knows the current fundamental and takes any quote mispriced by at least the edge."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("informed", cfg.bots.informed_rate)
        self._edge = cfg.informed_edge_ticks
        self._max_qty = cfg.informed_max_qty
        self._latency_us = cfg.bot_latency_us

    def wake(self, now: int, venue: Venue) -> int:
        value = venue.fundamental_at(now - self._latency_us)
        ask_px, ask_qty = venue.best(Side.SELL)
        bid_px, bid_qty = venue.best(Side.BUY)
        if ask_px is not None and value - ask_px >= self._edge:
            self._take(venue, Side.BUY, min(ask_qty, self._max_qty))
        elif bid_px is not None and bid_px - value >= self._edge:
            self._take(venue, Side.SELL, min(bid_qty, self._max_qty))
        return self._next(now, venue, venue.regime_at(now).informed_multiplier)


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


class Sniper(_TakerBot):
    """Hits stale quotes with immediate-or-cancel orders at the quote's price.

    Omniscient (the default worst case): sees the agent's own resting orders and the true
    value, so it targets only the agent. Realistic: sees only the public best bid and ask,
    whoever's they are, and a delayed, noisy estimate of the value."""

    def __init__(self, cfg: SimConfig, target: str) -> None:
        super().__init__("sniper", cfg.bots.sniper_rate)
        self._cfg = cfg
        self._target = target

    def wake(self, now: int, venue: Venue) -> int:
        cfg = self._cfg
        value = venue.fundamental_at(now - cfg.bot_latency_us)
        if cfg.sniper_realistic:
            value += venue.rng.gauss(0.0, cfg.sniper_noise_ticks)
            targets = [(side, *venue.best(side)) for side in (Side.BUY, Side.SELL)]
            targets = [(side, px, qty) for side, px, qty in targets if px is not None]
        else:
            targets = venue.orders_of(self._target)
        for side, px, qty in targets:
            stale_by = (px - value) if side is Side.BUY else (value - px)
            if stale_by >= self._cfg.sniper_edge_ticks:
                venue.bot_ioc(self._owner, self._next_id, side.opposite, px, min(qty, self._cfg.sniper_max_qty))
                self._next_id += 1
        return self._next(now, venue, venue.regime_at(now).informed_multiplier)


class AdaptiveSpoofer(_TakerBot):
    """A spoofer that learns. Each arm is a (side, size) pair; the reward of a round is
    the per-lot profit of its trade, marked to the mid at its next wake. Arms are chosen
    epsilon-greedily, so it drifts toward whatever fools the market maker most."""

    def __init__(self, cfg: SimConfig) -> None:
        super().__init__("adaptive_spoofer", cfg.bots.adaptive_spoof_rate)
        self._cfg = cfg
        self.arms = [(side, size) for side in (Side.BUY, Side.SELL) for size in cfg.adaptive_spoof_sizes]
        self.mean_reward = [0.0] * len(self.arms)
        self.pulls = [0] * len(self.arms)
        self._spoof: tuple[int, int] | None = None
        self._pending_reward: tuple[int, Side, float] | None = None

    def wake(self, now: int, venue: Venue) -> int:
        self._score_previous(now, venue)
        if self._spoof is not None:
            return self._trade(now, venue)
        arm = self._choose(venue.rng)
        side, size = self.arms[arm]
        px, _ = venue.best(side)
        if px is None:
            return self._next(now, venue)
        order_id = self._next_id
        self._next_id += 1
        if venue.bot_limit(self._owner, order_id, side, px, size):
            self._spoof = (order_id, arm)
            return now + self._cfg.spoof_hold_us
        return self._next(now, venue)

    def _trade(self, now: int, venue: Venue) -> int:
        order_id, arm = self._spoof
        self._spoof = None
        venue.bot_cancel(self._owner, order_id)
        trade_side = self.arms[arm][0].opposite
        avg_px = self._take(venue, trade_side, self._cfg.spoof_trade_qty)
        if avg_px is not None:
            self._pending_reward = (arm, trade_side, avg_px)
        return self._next(now, venue)

    def _score_previous(self, now: int, venue: Venue) -> None:
        if self._pending_reward is None:
            return
        mid = venue.mid_at(now)
        if mid is None:
            return
        arm, trade_side, avg_px = self._pending_reward
        self._pending_reward = None
        reward = trade_side.sign * (mid - avg_px)
        self.pulls[arm] += 1
        self.mean_reward[arm] += (reward - self.mean_reward[arm]) / self.pulls[arm]

    def _choose(self, rng: random.Random) -> int:
        untried = [i for i, n in enumerate(self.pulls) if n == 0]
        if untried:
            return rng.choice(untried)
        if rng.random() < self._cfg.adaptive_spoof_epsilon:
            return rng.randrange(len(self.arms))
        return max(range(len(self.arms)), key=lambda i: self.mean_reward[i])


def build_bots(cfg: SimConfig, target: str) -> list[Bot]:
    bots: list[Bot] = [LiquidityProvider(cfg)]
    if cfg.competitor:
        bots.append(CompetingMarketMaker(cfg))
    mix = cfg.bots
    if mix.noise_rate > 0:
        bots.append(NoiseTrader(cfg))
    if mix.informed_rate > 0:
        bots.append(InformedTrader(cfg))
    if mix.momentum_rate > 0:
        bots.append(MomentumTrader(cfg))
    if mix.spoof_rate > 0:
        bots.append(Spoofer(cfg))
    if mix.sniper_rate > 0:
        bots.append(Sniper(cfg, target))
    if mix.adaptive_spoof_rate > 0:
        bots.append(AdaptiveSpoofer(cfg))
    return bots
