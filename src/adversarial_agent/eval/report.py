import json
import os
import platform
import time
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


def paired_rows(records: list[RunRecord], treatment: str, control: str) -> list[dict[str, object]]:
    """Treatment minus control on the same scenario and seed. Pairing removes the
    market's own luck, which both strategies share, so the interval reflects only the
    difference the strategy makes."""
    by_key = {(r.scenario.name, r.strategy, r.seed): r for r in records}
    rows = []
    for scenario in dict.fromkeys(r.scenario.name for r in records):
        seeds = sorted(r.seed for r in records if r.scenario.name == scenario and r.strategy == treatment)
        pairs = [(by_key[(scenario, treatment, s)], by_key.get((scenario, control, s))) for s in seeds]
        pairs = [(t, c) for t, c in pairs if c is not None]
        if not pairs:
            continue
        pnl = mean_ci([(t.metrics.pnl - c.metrics.pnl) * TICK for t, c in pairs])
        drawdown = mean_ci([(t.metrics.max_drawdown - c.metrics.max_drawdown) * TICK for t, c in pairs])
        rows.append({
            "scenario": scenario,
            "held_out": pairs[0][0].scenario.held_out,
            "pnl_diff": pnl,
            "drawdown_diff": drawdown,
            "pnl_verdict": _verdict(*pnl, higher_is_better=True),
            "drawdown_verdict": _verdict(*drawdown, higher_is_better=False),
        })
    return rows


def _verdict(mean: float, half: float, higher_is_better: bool) -> str:
    if not half == half or abs(mean) <= half:  # NaN or interval contains zero
        return "no shown difference"
    return "better" if (mean > 0) == higher_is_better else "worse"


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


def _cpu_model() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def reference_loop_ns(iterations: int = 200_000, repeats: int = 5) -> float:
    """Nanoseconds per iteration of a fixed pure-Python loop, best of several repeats.
    Dividing decision latency by this gives a figure comparable across machines."""
    best = float("inf")
    for _ in range(repeats):
        start = time.perf_counter_ns()
        total = 0
        for i in range(iterations):
            total += i * i % 7
        best = min(best, (time.perf_counter_ns() - start) / iterations)
    return best


def environment(seeds: list[int], duration_s: float, workers: int, reference_ns: float) -> dict[str, object]:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": _cpu_model(),
        "logical_cpus": os.cpu_count(),
        "worker_processes": workers,
        "reference_loop_ns": round(reference_ns, 2),
        "seeds": seeds,
        "duration_s_per_run": duration_s,
    }


def markdown(
    rows: list[dict[str, object]],
    paired: list[dict[str, object]],
    latency: list[dict[str, object]],
    env: dict[str, object],
) -> str:
    lines = [
        "# Evaluation report",
        "",
        "Mean ± 95% Student-t half-width across seeds. PnL and drawdown in price units after flattening "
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
    lines += ["", "## Toxicity filter vs no filter, paired by seed", "",
              "Filter minus no filter on identical markets. A verdict needs the interval to exclude zero.", "",
              "| Scenario | Held out | PnL difference | Verdict | Drawdown difference | Verdict |",
              "|---|---|---|---|---|---|"]
    for r in paired:
        lines.append(
            f"| {r['scenario']} | {'yes' if r['held_out'] else 'no'} | {_fmt(*r['pnl_diff'], 2)} | {r['pnl_verdict']} "
            f"| {_fmt(*r['drawdown_diff'], 2)} | {r['drawdown_verdict']} |"
        )
    ref = env["reference_loop_ns"]
    lines += ["", "## Decision latency (agent.on_event, wall clock)", "",
              "Timed in a single process on the mixed and adaptive_adversaries scenarios, two seeds. "
              "The last column divides p50 by the reference loop time, which is comparable across machines.", "",
              "| Strategy | Decisions | p50 µs | p99 µs | p50 in reference loops |", "|---|---|---|---|---|"]
    for r in latency:
        lines.append(
            f"| {r['strategy']} | {r['decisions']} | {r['p50_us']:.1f} | {r['p99_us']:.1f} "
            f"| {r['p50_us'] * NS_PER_US / ref:.0f} |"
        )
    lines += ["", "## Environment", "", "```", json.dumps(env, indent=2), "```", ""]
    return "\n".join(lines)


def records_json(records: list[RunRecord]) -> list[dict[str, object]]:
    return [
        {"scenario": r.scenario.name, "strategy": r.strategy, "seed": r.seed, **asdict(r.metrics)}
        for r in records
    ]
