"""Opponent mixes. Held-out scenarios change market parameters the strategy was never
looked at under; they are reported separately and must not be used for tuning."""

from dataclasses import dataclass, replace

from adversarial_agent.core.config import BotMix, Regime, RegimeConfig, SimConfig


@dataclass(frozen=True)
class Scenario:
    name: str
    sim: SimConfig
    held_out: bool = False


CYCLE = RegimeConfig(
    regimes=(
        Regime("calm", vol_multiplier=0.5, noise_multiplier=1.0, informed_multiplier=0.5, mean_duration_s=8.0),
        Regime("normal"),
        Regime("volatile", vol_multiplier=2.5, noise_multiplier=1.5, informed_multiplier=2.0, mean_duration_s=6.0),
        Regime("toxic_burst", vol_multiplier=1.5, noise_multiplier=0.5, informed_multiplier=5.0, mean_duration_s=3.0),
    ),
    jump_rate_per_s=0.05,
    jump_sd_ticks=8.0,
)

NEWS_SHOCKS = RegimeConfig(
    regimes=(
        Regime("quiet", vol_multiplier=0.7, informed_multiplier=0.7, mean_duration_s=10.0),
        Regime("news", vol_multiplier=2.0, informed_multiplier=4.0, mean_duration_s=4.0),
    ),
    jump_rate_per_s=0.2,
    jump_sd_ticks=15.0,
)


def scenarios(duration_s: float) -> list[Scenario]:
    base = SimConfig(duration_s=duration_s)
    mixed = BotMix(noise_rate=5, informed_rate=2, momentum_rate=1, spoof_rate=0.5)
    return [
        Scenario("noise", replace(base, bots=BotMix(noise_rate=5))),
        Scenario("informed", replace(base, bots=BotMix(noise_rate=2, informed_rate=4))),
        Scenario("momentum", replace(base, bots=BotMix(noise_rate=2, momentum_rate=3))),
        Scenario("spoofing", replace(base, bots=BotMix(noise_rate=2, spoof_rate=2))),
        Scenario("mixed", replace(base, bots=mixed)),
        Scenario("regime_switching", replace(base, bots=mixed, regimes=CYCLE)),
        Scenario(
            "adaptive_adversaries",
            replace(base, bots=BotMix(noise_rate=4, sniper_rate=3, adaptive_spoof_rate=2), regimes=CYCLE),
        ),
        Scenario(
            "heldout_high_vol",
            replace(base, bots=replace(mixed, informed_rate=3), fundamental_vol_ticks_per_sqrt_s=3.0),
            held_out=True,
        ),
        Scenario(
            "heldout_news_shocks",
            replace(base, bots=replace(mixed, sniper_rate=2, adaptive_spoof_rate=1), regimes=NEWS_SHOCKS),
            held_out=True,
        ),
        Scenario(
            "heldout_slow_feed",
            replace(base, bots=mixed, lp_lag_us=600_000, latency_min_us=5_000, latency_max_us=20_000),
            held_out=True,
        ),
    ]
