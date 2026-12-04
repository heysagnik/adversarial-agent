from dataclasses import dataclass

from mm.core.config import StrategyConfig
from mm.core.types import Side


@dataclass(frozen=True)
class SideToxicity:
    """Scores in [0, 1]; higher means quoting that side is more likely to be picked off."""

    bid: float
    ask: float


NO_TOXICITY = SideToxicity(0.0, 0.0)


def side_toxicity(markout_ewma: dict[Side, float], flow_imbalance: float, cfg: StrategyConfig) -> SideToxicity:
    """Our bid is toxic when recent buy fills lost money and sellers are aggressing;
    the ask mirrors that. Each component is clipped to [0, 1] before weighting."""

    def score(side: Side) -> float:
        markout_part = min(1.0, max(0.0, -markout_ewma[side]) / cfg.toxicity_markout_scale_ticks)
        # Aggression against our bid is selling, which is negative imbalance.
        flow_part = max(0.0, -side.sign * flow_imbalance)
        return cfg.toxicity_markout_weight * markout_part + cfg.toxicity_flow_weight * flow_part

    return SideToxicity(score(Side.BUY), score(Side.SELL))
