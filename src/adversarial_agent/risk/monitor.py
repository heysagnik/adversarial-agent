"""Decides whether the agent may quote. Stale data halts until fresh data arrives; a
fast loss pauses quoting for a cooldown; a drawdown breach or a fill anomaly latches the
kill switch for the rest of the run."""

from collections import deque

from adversarial_agent.core.config import RiskConfig


class RiskMonitor:
    def __init__(self, config: RiskConfig) -> None:
        self._config = config
        self.peak_equity = 0
        self.max_drawdown = 0
        self.kill_reason: str | None = None
        self.stale = True
        self.paused_until: int | None = None
        self.pauses = 0
        self._recent: deque[tuple[int, int]] = deque()  # (ts, equity), equity decreasing from the front

    @property
    def halted(self) -> bool:
        return self.stale or self.paused or self.kill_reason is not None

    @property
    def paused(self) -> bool:
        return self.paused_until is not None

    def update_staleness(self, stale: bool) -> None:
        self.stale = stale

    def update_equity(self, equity: int | None, now: int = 0) -> None:
        if self.paused_until is not None and now >= self.paused_until:
            self.paused_until = None
        if equity is None:
            return
        self._check_fast_loss(equity, now)
        self.peak_equity = max(self.peak_equity, equity)
        drawdown = self.peak_equity - equity
        self.max_drawdown = max(self.max_drawdown, drawdown)
        if drawdown > self._config.max_drawdown:
            self.kill("drawdown")

    def _check_fast_loss(self, equity: int, now: int) -> None:
        """Peak equity within the window, kept in a monotonic deque so each update is O(1)
        amortised."""
        cfg = self._config
        if cfg.pause_loss <= 0:
            return
        while self._recent and self._recent[0][0] < now - cfg.pause_window_us:
            self._recent.popleft()
        while self._recent and self._recent[-1][1] <= equity:
            self._recent.pop()
        self._recent.append((now, equity))
        if self.paused_until is None and self._recent[0][1] - equity > cfg.pause_loss:
            self.paused_until = now + cfg.pause_cooldown_us
            self.pauses += 1
            self._recent.clear()

    def kill(self, reason: str) -> None:
        if self.kill_reason is None:
            self.kill_reason = reason
