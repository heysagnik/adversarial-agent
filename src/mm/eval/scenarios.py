"""Opponent mixes. Held-out scenarios change market parameters the strategy was never
looked at under; they are reported separately and must not be used for tuning."""

from dataclasses import dataclass, replace

from mm.core.config import BotMix, SimConfig


@dataclass(frozen=True)
class Scenario:
    name: str
    sim: SimConfig
    held_out: bool = False


def scenarios(duration_s: float) -> list[Scenario]:
    base = SimConfig(duration_s=duration_s)
    mixed = BotMix(noise_rate=5, informed_rate=2, momentum_rate=1, spoof_rate=0.5)
    return [
        Scenario("noise", replace(base, bots=BotMix(noise_rate=5))),
        Scenario("informed", replace(base, bots=BotMix(noise_rate=2, informed_rate=4))),
        Scenario("momentum", replace(base, bots=BotMix(noise_rate=2, momentum_rate=3))),
        Scenario("spoofing", replace(base, bots=BotMix(noise_rate=2, spoof_rate=2))),
        Scenario("mixed", replace(base, bots=mixed)),
        Scenario(
            "heldout_high_vol",
            replace(base, bots=replace(mixed, informed_rate=3), fundamental_vol_ticks_per_sqrt_s=3.0),
            held_out=True,
        ),
        Scenario(
            "heldout_slow_feed",
            replace(base, bots=mixed, lp_lag_us=600_000, latency_min_us=5_000, latency_max_us=20_000),
            held_out=True,
        ),
    ]
