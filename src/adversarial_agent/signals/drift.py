"""Fast estimators: the recent drift of the fair price and our own fill rate."""

import math

from adversarial_agent.core.config import US_PER_S


class Drift:
    """Exponentially weighted sum of fair-price changes, in ticks. Positive means the
    price has been rising over roughly the last half-life."""

    def __init__(self, halflife_s: float) -> None:
        self._tau_us = halflife_s * US_PER_S / math.log(2)
        self._last_fair: float | None = None
        self._last_ts: int | None = None
        self._value = 0.0

    def update(self, now: int, fair: float) -> None:
        if self._last_fair is not None and self._last_ts is not None:
            self._value = self.value_at(now) + (fair - self._last_fair)
        self._last_fair, self._last_ts = fair, now

    def value_at(self, now: int) -> float:
        if self._last_ts is None:
            return 0.0
        return self._value * math.exp(-max(0, now - self._last_ts) / self._tau_us)


class RateEstimator:
    """Events per second with exponential forgetting; starts at zero."""

    def __init__(self, halflife_s: float) -> None:
        self._tau_us = halflife_s * US_PER_S / math.log(2)
        self._weight = 0.0
        self._last_ts: int | None = None
        self._start_ts: int | None = None

    def add(self, now: int, count: float = 1.0) -> None:
        self._decay_to(now)
        self._weight += count

    def rate_per_s(self, now: int) -> float:
        if self._start_ts is None:
            return 0.0
        self._decay_to(now)
        # Effective window: elapsed time early on, the time constant once warmed up.
        window_us = self._tau_us * (1 - math.exp(-(now - self._start_ts) / self._tau_us))
        return self._weight / (window_us / US_PER_S) if window_us > 0 else 0.0

    def _decay_to(self, now: int) -> None:
        if self._last_ts is None:
            self._start_ts = self._last_ts = now
            return
        self._weight *= math.exp(-max(0, now - self._last_ts) / self._tau_us)
        self._last_ts = now
