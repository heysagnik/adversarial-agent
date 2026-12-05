"""Time-varying market conditions: a regime timeline and the fundamental price it drives."""

import bisect
import math
import random
from dataclasses import dataclass

from adversarial_agent.core.config import US_PER_S, Regime, RegimeConfig, SimConfig


@dataclass(frozen=True)
class RegimeTimeline:
    starts: tuple[int, ...]
    regimes: tuple[Regime, ...]

    def at(self, ts: int) -> Regime:
        index = max(0, bisect.bisect_right(self.starts, ts) - 1)
        return self.regimes[index]


def build_timeline(cfg: RegimeConfig, end_us: int, rng: random.Random) -> RegimeTimeline:
    starts = [0]
    chosen = [rng.choice(cfg.regimes)]
    while True:
        duration_us = int(rng.expovariate(1 / chosen[-1].mean_duration_s) * US_PER_S)
        next_start = starts[-1] + max(1, duration_us)
        if next_start > end_us:
            break
        others = [r for r in cfg.regimes if r is not chosen[-1]] or list(cfg.regimes)
        starts.append(next_start)
        chosen.append(rng.choice(others))
    return RegimeTimeline(tuple(starts), tuple(chosen))


def fundamental_path(sim: SimConfig, timeline: RegimeTimeline, end_us: int, rng: random.Random) -> list[float]:
    """Gaussian steps scaled by the current regime's volatility, plus Poisson news jumps.
    Index i holds the value from i * fundamental_step_us."""
    step_s = sim.fundamental_step_us / US_PER_S
    base_sd = sim.fundamental_vol_ticks_per_sqrt_s * math.sqrt(step_s)
    jump_probability = sim.regimes.jump_rate_per_s * step_s
    path = [float(sim.initial_price)]
    for step in range(end_us // sim.fundamental_step_us + 1):
        regime = timeline.at(step * sim.fundamental_step_us)
        move = rng.gauss(0.0, base_sd * regime.vol_multiplier)
        # Drawing only when jumps are enabled keeps steady-market paths unchanged.
        if jump_probability > 0 and rng.random() < jump_probability:
            move += rng.gauss(0.0, sim.regimes.jump_sd_ticks)
        path.append(path[-1] + move)
    return path
