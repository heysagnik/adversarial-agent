from adversarial_agent.core.events import BookUpdate


class MarketView:
    """The latest top of book seen by the agent and when it arrived."""

    def __init__(self) -> None:
        self.top: BookUpdate | None = None
        self.last_update_ts: int | None = None

    def on_book(self, update: BookUpdate) -> None:
        self.top = update
        self.last_update_ts = update.ts

    @property
    def best_bid(self) -> int | None:
        return self.top.bid_px if self.top else None

    @property
    def best_ask(self) -> int | None:
        return self.top.ask_px if self.top else None

    @property
    def mid(self) -> float | None:
        if self.top is None or self.top.bid_px is None or self.top.ask_px is None:
            return None
        return (self.top.bid_px + self.top.ask_px) / 2

    def is_stale(self, now: int, stale_after_us: int) -> bool:
        return self.last_update_ts is None or now - self.last_update_ts > stale_after_us
