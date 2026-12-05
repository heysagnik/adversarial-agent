import math

from adversarial_agent.core.config import US_PER_S


class EwmaVolatility:
    """Exponentially weighted realised variance rate of the mid, in ticks^2 per second.

    Each squared move is added with weight 1/tau and the total decays as exp(-dt/tau),
    so the estimate converges to the rate of squared moves per second. Unlike dividing
    each move by its own interval, this stays finite when two updates share a timestamp.
    """

    def __init__(self, halflife_s: float, initial_vol_ticks_per_sqrt_s: float) -> None:
        self._tau_s = halflife_s / math.log(2)
        self.variance_per_s = initial_vol_ticks_per_sqrt_s**2
        self._last_ts: int | None = None
        self._last_mid: float | None = None

    def update(self, ts: int, mid: float) -> None:
        if self._last_ts is not None and self._last_mid is not None:
            dt_s = max(0, ts - self._last_ts) / US_PER_S
            move = mid - self._last_mid
            self.variance_per_s = self.variance_per_s * math.exp(-dt_s / self._tau_s) + move * move / self._tau_s
        self._last_ts = ts
        self._last_mid = mid
