import math
from dataclasses import dataclass

from adversarial_agent.core.config import US_PER_S, StrategyConfig
from adversarial_agent.core.types import Side


@dataclass(frozen=True)
class SideToxicity:
    """Scores in [0, 1]; higher means quoting that side is more likely to be picked off."""

    bid: float
    ask: float


NO_TOXICITY = SideToxicity(0.0, 0.0)


@dataclass(frozen=True)
class SideWidening:
    """Extra half-spread in ticks per side."""

    bid: float
    ask: float


NO_WIDENING = SideWidening(0.0, 0.0)


def fill_guard(last_fill_ts: dict[Side, int | None], now: int, cfg: StrategyConfig) -> SideWidening:
    """Steps a side back right after it is filled, decaying with the configured half-life.

    Informed traders and snipers hit a quote because it is stale, and they come back for
    the same price while it stays stale; uninformed flow arrives at random and barely
    notices a short widening. Measured in this simulator: fills from informed bots and
    the sniper lose about 2.7 ticks per lot within 500 ms, noise fills earn about 2.
    """
    if cfg.fill_guard_ticks <= 0:
        return NO_WIDENING
    tau_us = cfg.fill_guard_halflife_s * US_PER_S / math.log(2)

    def extra(side: Side) -> float:
        ts = last_fill_ts[side]
        if ts is None:
            return 0.0
        return cfg.fill_guard_ticks * math.exp(-max(0, now - ts) / tau_us)

    return SideWidening(extra(Side.BUY), extra(Side.SELL))


def danger(drift_ticks: float, cfg: StrategyConfig) -> tuple[SideWidening, SideToxicity]:
    """Widening and a pull flag for the side a fast price move is running into.

    Toxic fills look normal when they happen, so averaged markouts react too late. A
    sniper or informed trader hits the quote the price is moving through, so the side in
    the path of the drift is stepped back at once. The pull flag reuses SideToxicity with
    1.0 meaning pull."""
    if cfg.danger_widen_per_tick <= 0 and cfg.danger_pull_ticks <= 0:
        return NO_WIDENING, NO_TOXICITY
    up, down = max(0.0, drift_ticks), max(0.0, -drift_ticks)
    widen = SideWidening(bid=cfg.danger_widen_per_tick * down, ask=cfg.danger_widen_per_tick * up)
    pull_at = cfg.danger_pull_ticks
    pull = SideToxicity(
        bid=1.0 if pull_at > 0 and down >= pull_at else 0.0,
        ask=1.0 if pull_at > 0 and up >= pull_at else 0.0,
    )
    return widen, pull


def side_toxicity(markout_ewma: dict[Side, float], flow_imbalance: float, cfg: StrategyConfig) -> SideToxicity:
    """Our bid is toxic when recent buy fills lost money and sellers are aggressing;
    the ask mirrors that. Each component is clipped to [0, 1] before weighting."""

    def score(side: Side) -> float:
        markout_part = min(1.0, max(0.0, -markout_ewma[side]) / cfg.toxicity_markout_scale_ticks)
        # Aggression against our bid is selling, which is negative imbalance.
        flow_part = max(0.0, -side.sign * flow_imbalance)
        return cfg.toxicity_markout_weight * markout_part + cfg.toxicity_flow_weight * flow_part

    return SideToxicity(score(Side.BUY), score(Side.SELL))
