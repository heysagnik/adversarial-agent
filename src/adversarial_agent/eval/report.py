import json
import platform
from dataclasses import asdict

from adversarial_agent.eval.experiment import RunRecord
from adversarial_agent.eval.metrics import mean_ci, percentile

NS_PER_US = 1_000
TICK = 0.01


def _fmt(mean: float, half: float, digits: int = 1) -> str:
    return f"{mean:.{digits}f} ± {half:.{digits}f}"


def summary_rows(records: list[RunRecord]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str], list[RunRecord]] = {}
    for record in records:
        groups.setdefault((record.scenario.name, record.strategy), []).append(record)
    rows = []
    for (scenario, strategy), group in groups.items():
        markouts = [r.metrics.markout_per_lot for r in group if r.metrics.markout_per_lot is not None]
        rows.append({
            "scenario": scenario,
            "held_out": group[0].scenario.held_out,
            "strategy": strategy,
            "runs": len(group),
            "pnl": mean_ci([r.metrics.pnl * TICK for r in group]),
            "max_drawdown": mean_ci([r.metrics.max_drawdown * TICK for r in group]),
            "mean_abs_inventory": mean_ci([r.metrics.mean_abs_inventory for r in group]),
            "sharpe": mean_ci([r.metrics.sharpe for r in group]),
            "markout_ticks_per_lot": mean_ci(markouts),
            "fills": mean_ci([float(r.metrics.fills) for r in group]),
            "violations": sum(r.metrics.violations for r in group),
            "kills": sum(r.metrics.kill_reason is not None for r in group),
        })
    return rows


def latency_rows(records: list[RunRecord]) -> list[dict[str, object]]:
    by_strategy: dict[str, list[int]] = {}
    for record in records:
        by_strategy.setdefault(record.strategy, []).extend(record.decision_ns)
    return [
        {
            "strategy": name,
            "decisions": len(ns),
            "p50_us": percentile(ns, 50) / NS_PER_US,
            "p99_us": percentile(ns, 99) / NS_PER_US,
        }
        for name, ns in by_strategy.items()
    ]


def environment(seeds: list[int], duration_s: float) -> dict[str, object]:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "seeds": seeds,
        "duration_s_per_run": duration_s,
    }


def markdown(rows: list[dict[str, object]], latency: list[dict[str, object]], env: dict[str, object]) -> str:
    lines = [
        "# Evaluation report",
        "",
        "Mean ± 95% half-width across seeds. PnL and drawdown in price units after flattening "
        "at taker cost; markout in ticks per lot at the configured horizon (negative = adversely selected).",
        "",
        "| Scenario | Held out | Strategy | PnL | Max DD | Mean abs inv | Sharpe | Markout | Fills | Violations | Kills |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['scenario']} | {'yes' if r['held_out'] else 'no'} | {r['strategy']} | {_fmt(*r['pnl'])} "
            f"| {_fmt(*r['max_drawdown'])} | {_fmt(*r['mean_abs_inventory'])} | {_fmt(*r['sharpe'], 2)} "
            f"| {_fmt(*r['markout_ticks_per_lot'], 2)} | {_fmt(*r['fills'], 0)} | {r['violations']} | {r['kills']} |"
        )
    lines += ["", "## Decision latency (agent.on_event, wall clock)", "",
              "| Strategy | Decisions | p50 µs | p99 µs |", "|---|---|---|---|"]
    for r in latency:
        lines.append(f"| {r['strategy']} | {r['decisions']} | {r['p50_us']:.1f} | {r['p99_us']:.1f} |")
    lines += ["", "## Environment", "", "```", json.dumps(env, indent=2), "```", ""]
    return "\n".join(lines)


def records_json(records: list[RunRecord]) -> list[dict[str, object]]:
    return [
        {"scenario": r.scenario.name, "strategy": r.strategy, "seed": r.seed, **asdict(r.metrics)}
        for r in records
    ]
