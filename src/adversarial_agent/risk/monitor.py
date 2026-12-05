"""Decides whether the agent may quote. Stale data halts until fresh data arrives;
a drawdown breach or a fill anomaly latches the kill switch for the rest of the run."""

from adversarial_agent.core.config import RiskConfig


class RiskMonitor:
    def __init__(self, config: RiskConfig) -> None:
        self._config = config
        self.peak_equity = 0
        self.max_drawdown = 0
        self.kill_reason: str | None = None
        self.stale = True

    @property
    def halted(self) -> bool:
        return self.stale or self.kill_reason is not None

    def update_staleness(self, stale: bool) -> None:
        self.stale = stale

    def update_equity(self, equity: int | None) -> None:
        if equity is None:
            return
        self.peak_equity = max(self.peak_equity, equity)
        drawdown = self.peak_equity - equity
        self.max_drawdown = max(self.max_drawdown, drawdown)
        if drawdown > self._config.max_drawdown:
            self.kill("drawdown")

    def kill(self, reason: str) -> None:
        if self.kill_reason is None:
            self.kill_reason = reason
