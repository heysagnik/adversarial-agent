"""All tunable parameters. Prices are integer ticks (0.01), quantities integer lots,
cash integer tick-lots, times integer microseconds unless the name says otherwise."""

from dataclasses import dataclass, field

BPS_DENOMINATOR = 10_000
US_PER_S = 1_000_000


@dataclass(frozen=True)
class FeeConfig:
    maker_bps: int = 0
    taker_bps: int = 2

    def fee(self, px: int, qty: int, is_maker: bool) -> int:
        bps = self.maker_bps if is_maker else self.taker_bps
        # Ceiling division: fees are never understated.
        return -(-px * qty * bps // BPS_DENOMINATOR)


@dataclass(frozen=True)
class RiskConfig:
    position_limit: int = 100
    min_order_qty: int = 1
    max_order_qty: int = 10
    # 500 price units at a 0.01 tick is 50,000 tick-lots of cash.
    max_drawdown: int = 50_000
    stale_after_us: int = 500_000


@dataclass(frozen=True)
class StrategyConfig:
    risk_aversion: float = 0.02
    horizon_s: float = 1.0
    fill_intensity_k: float = 1.0
    min_half_spread_ticks: int = 1
    base_size: int = 5
    fair_imbalance_weight: float = 1.0
    vol_halflife_s: float = 5.0
    initial_vol_ticks_per_sqrt_s: float = 1.0
    markout_horizon_us: int = 1_000_000
    markout_halflife_fills: float = 20.0
    flow_halflife_s: float = 2.0
    toxicity_enabled: bool = True
    toxicity_markout_scale_ticks: float = 2.0
    toxicity_markout_weight: float = 0.6
    # Chosen by `adversarial_agent.eval.tune --grid toxicity`: the trade-flow signal lowered PnL in every
    # tuning scenario (noise and spoofed flow move it), so only markouts score toxicity.
    toxicity_flow_weight: float = 0.0
    toxicity_pull_threshold: float = 0.8
    toxicity_widen_factor: float = 2.0
    fill_guard_ticks: float = 0.0
    fill_guard_halflife_s: float = 0.3
    fixed_half_spread_ticks: int = 2


@dataclass(frozen=True)
class AgentConfig:
    fees: FeeConfig = field(default_factory=FeeConfig)
    risk: RiskConfig = field(default_factory=RiskConfig)
    strategy: StrategyConfig = field(default_factory=StrategyConfig)


@dataclass(frozen=True)
class BotMix:
    """Arrival rates per second; zero disables a bot."""

    noise_rate: float = 0.0
    informed_rate: float = 0.0
    momentum_rate: float = 0.0
    spoof_rate: float = 0.0
    sniper_rate: float = 0.0
    adaptive_spoof_rate: float = 0.0


@dataclass(frozen=True)
class Regime:
    """A market state. Multipliers scale the base volatility and bot arrival rates."""

    name: str
    vol_multiplier: float = 1.0
    noise_multiplier: float = 1.0
    informed_multiplier: float = 1.0
    mean_duration_s: float = 10.0

    def __post_init__(self) -> None:
        multipliers = (self.vol_multiplier, self.noise_multiplier, self.informed_multiplier)
        if min(multipliers) <= 0 or self.mean_duration_s <= 0:
            raise ValueError(f"regime {self.name}: multipliers and duration must be positive")


STEADY = Regime("steady")


@dataclass(frozen=True)
class RegimeConfig:
    """Regimes switch after exponentially distributed durations, each time to a
    different regime chosen uniformly. News jumps arrive as a Poisson process."""

    regimes: tuple[Regime, ...] = (STEADY,)
    jump_rate_per_s: float = 0.0
    jump_sd_ticks: float = 0.0


@dataclass(frozen=True)
class SimConfig:
    duration_s: float = 60.0
    initial_price: int = 10_000
    fundamental_vol_ticks_per_sqrt_s: float = 1.5
    fundamental_step_us: int = 100_000
    latency_min_us: int = 1_000
    latency_max_us: int = 10_000
    timer_interval_us: int = 100_000
    lp_refresh_us: int = 50_000
    lp_lag_us: int = 300_000
    lp_half_spread_ticks: int = 3
    lp_levels: int = 5
    lp_level_qty: int = 10
    lp_qty_jitter: int = 5
    # Permanent impact: each aggressive lot moves the true value this far in its direction.
    impact_ticks_per_lot: float = 0.05
    competitor: bool = True
    competitor_refresh_us: int = 20_000
    competitor_lag_us: int = 100_000
    competitor_half_spread_ticks: int = 1
    competitor_qty: int = 5
    competitor_skew_ticks_per_lot: float = 0.05
    competitor_max_position: int = 50
    noise_max_qty: int = 5
    informed_edge_ticks: int = 1
    informed_max_qty: int = 5
    momentum_lookback_us: int = 500_000
    momentum_threshold_ticks: int = 2
    momentum_qty: int = 3
    spoof_qty: int = 60
    spoof_hold_us: int = 30_000
    spoof_trade_qty: int = 4
    adaptive_spoof_sizes: tuple[int, ...] = (20, 60, 120)
    adaptive_spoof_epsilon: float = 0.1
    sniper_edge_ticks: int = 1
    sniper_max_qty: int = 10
    outage_start_s: float | None = None
    outage_end_s: float | None = None
    flatten_penalty_ticks: int = 10
    bots: BotMix = field(default_factory=BotMix)
    regimes: RegimeConfig = field(default_factory=RegimeConfig)
