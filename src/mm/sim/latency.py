import random


class LatencyChannel:
    """One-way link with uniform jitter that never reorders messages, as over TCP."""

    def __init__(self, rng: random.Random, min_us: int, max_us: int) -> None:
        self._rng = rng
        self._min_us = min_us
        self._max_us = max_us
        self._last_delivery = 0

    def delivery_time(self, now: int) -> int:
        delivery = max(self._last_delivery, now + self._rng.randint(self._min_us, self._max_us))
        self._last_delivery = delivery
        return delivery
