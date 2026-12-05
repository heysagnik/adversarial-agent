import math
import statistics
from dataclasses import dataclass

from adversarial_agent.agent import MarketMakerAgent
from adversarial_agent.sim.simulator import SimResult

Z_95 = 1.96


@dataclass(frozen=True)
class RunMetrics:
    pnl: int
    max_drawdown: int
    mean_abs_inventory: float
    sharpe: float
    markout_per_lot: float | None
    fills: int
    volume: int
    violations: int
    kill_reason: str | None


def max_drawdown(equity: tuple[int, ...]) -> int:
    peak = 0
    worst = 0
    for value in equity:
        peak = max(peak, value)
        worst = max(worst, peak - value)
    return worst


def sharpe(equity: tuple[int, ...]) -> float:
    """Mean over standard deviation of per-sample equity changes, times sqrt(samples):
    a per-run ratio, not annualised. Zero when equity never moves."""
    steps = [b - a for a, b in zip(equity, equity[1:])]
    if len(steps) < 2:
        return 0.0
    sd = statistics.pstdev(steps)
    return 0.0 if sd == 0 else statistics.fmean(steps) / sd * math.sqrt(len(steps))


def run_metrics(result: SimResult, agent: MarketMakerAgent) -> RunMetrics:
    inventory = result.inventory
    return RunMetrics(
        pnl=result.final_pnl,
        max_drawdown=max_drawdown(result.equity),
        mean_abs_inventory=statistics.fmean(abs(q) for q in inventory) if inventory else 0.0,
        sharpe=sharpe(result.equity),
        markout_per_lot=agent.signals.markouts.mean_per_lot,
        fills=len(result.agent_executions),
        volume=sum(e.qty for e in result.agent_executions),
        violations=len(result.invariant_violations),
        kill_reason=agent.monitor.kill_reason,
    )


def t_95(df: int) -> float:
    """Two-sided 95% Student-t critical value, by the Cornish-Fisher expansion around the
    normal quantile. Within 0.5% of exact for df >= 3 (2.365 exact at df 7, 2.357 here)."""
    if df < 1:
        return math.nan
    z = Z_95
    return z + (z**3 + z) / (4 * df) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * df**2)


def mean_ci(values: list[float]) -> tuple[float, float]:
    """Mean and 95% half-width of the mean, using the t-distribution for small samples."""
    if not values:
        return math.nan, math.nan
    mean = statistics.fmean(values)
    if len(values) < 2:
        return mean, math.nan
    return mean, t_95(len(values) - 1) * statistics.stdev(values) / math.sqrt(len(values))


def percentile(values: list[int], pct: float) -> int:
    """Nearest-rank percentile."""
    if not values:
        raise ValueError("percentile of empty list")
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]
