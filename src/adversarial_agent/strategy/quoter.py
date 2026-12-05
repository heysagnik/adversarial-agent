import math
from dataclasses import dataclass
from typing import Protocol

from adversarial_agent.core.config import StrategyConfig
from adversarial_agent.strategy.toxicity import NO_TOXICITY, NO_WIDENING, SideToxicity, SideWidening


@dataclass(frozen=True)
class Quote:
    px: int
    qty: int


@dataclass(frozen=True)
class QuotePair:
    bid: Quote | None
    ask: Quote | None


@dataclass(frozen=True)
class QuoteInputs:
    fair: float
    mid: float
    variance_per_s: float
    position: int
    toxicity: SideToxicity
    best_bid: int
    best_ask: int
    fee_floor_ticks: int
    guard: SideWidening = NO_WIDENING
    horizon_s: float | None = None


class Quoter(Protocol):
    def quote(self, inputs: QuoteInputs) -> QuotePair: ...


def _place_inside_book(bid_px: int, ask_px: int, x: QuoteInputs) -> tuple[int, int]:
    """Keeps quotes passive. Clamping only lowers the bid and raises the ask,
    so bid < ask is preserved."""
    return min(bid_px, x.best_ask - 1), max(ask_px, x.best_bid + 1)


class AvellanedaStoikovQuoter:
    """Avellaneda-Stoikov (2008) with a constant horizon instead of time to close:
    reservation r = s - q*gamma*sigma^2*T and half spread
    gamma*sigma^2*T/2 + ln(1 + gamma/k)/gamma, floored at the fee plus one tick."""

    def __init__(self, cfg: StrategyConfig) -> None:
        self._cfg = cfg

    def quote(self, x: QuoteInputs) -> QuotePair:
        cfg = self._cfg
        gamma = cfg.risk_aversion
        horizon = cfg.horizon_s if x.horizon_s is None else x.horizon_s
        risk_term = gamma * x.variance_per_s * horizon
        reservation = x.fair - x.position * risk_term
        half = risk_term / 2 + math.log(1 + gamma / cfg.fill_intensity_k) / gamma
        half = max(half, cfg.min_half_spread_ticks + x.fee_floor_ticks)

        toxicity = x.toxicity if cfg.toxicity_enabled else NO_TOXICITY
        guard = x.guard if cfg.toxicity_enabled else NO_WIDENING
        bid_half, bid_qty = self._adjust(half, toxicity.bid)
        ask_half, ask_qty = self._adjust(half, toxicity.ask)
        bid_qty, ask_qty = self._skew_size(bid_qty, ask_qty, x.position)
        bid_half += guard.bid
        ask_half += guard.ask
        bid_px, ask_px = _place_inside_book(math.floor(reservation - bid_half), math.ceil(reservation + ask_half), x)
        return QuotePair(
            Quote(bid_px, bid_qty) if bid_qty > 0 else None,
            Quote(ask_px, ask_qty) if ask_qty > 0 else None,
        )

    def _skew_size(self, bid_qty: int, ask_qty: int, position: int) -> tuple[int, int]:
        """Long: buy less, sell more. A pulled side (qty 0) stays pulled."""
        cfg = self._cfg
        if cfg.size_skew <= 0:
            return bid_qty, ask_qty
        lean = max(-1.0, min(1.0, position / cfg.size_skew_scale_lots)) * cfg.size_skew
        scale = lambda qty, factor: 0 if qty == 0 else max(1, round(qty * factor))
        return scale(bid_qty, 1 - lean), scale(ask_qty, 1 + lean)

    def _adjust(self, half: float, toxicity: float) -> tuple[float, int]:
        """Widens and shrinks a side in proportion to its toxicity; pulls it past the threshold."""
        cfg = self._cfg
        if toxicity >= cfg.toxicity_pull_threshold:
            return half, 0
        qty = max(1, round(cfg.base_size * (1 - toxicity)))
        return half * (1 + cfg.toxicity_widen_factor * toxicity), qty


class FixedSpreadQuoter:
    """Baseline: symmetric quotes a fixed distance around the mid, no skew, no toxicity filter."""

    def __init__(self, cfg: StrategyConfig) -> None:
        self._cfg = cfg

    def quote(self, x: QuoteInputs) -> QuotePair:
        half = self._cfg.fixed_half_spread_ticks + x.fee_floor_ticks
        bid_px, ask_px = _place_inside_book(math.floor(x.mid - half), math.ceil(x.mid + half), x)
        size = self._cfg.base_size
        return QuotePair(Quote(bid_px, size), Quote(ask_px, size))
