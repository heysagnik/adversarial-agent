"""Runs every scenario and strategy over the seeds and writes the report to --out."""

import argparse
import json
import os
import sys
from pathlib import Path

from adversarial_agent.core.config import AgentConfig
from adversarial_agent.eval.experiment import run_grid, strategies
from adversarial_agent.eval.report import (
    environment, latency_rows, markdown, paired_rows, records_json, reference_loop_ns, summary_rows,
)
from adversarial_agent.eval.scenarios import calibrated_scenario, scenarios


LATENCY_SCENARIOS = ("mixed", "adaptive_adversaries")
LATENCY_SEEDS = 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent", description=__doc__)
    parser.add_argument("--seeds", type=int, default=32)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 1, help="parallel processes; 1 runs serially")
    parser.add_argument("--duration", type=float, default=30.0, help="simulated seconds per run")
    parser.add_argument("--out", type=Path, default=Path("out"))
    parser.add_argument("--calibration", type=Path, help="JSON from adversarial_agent.eval.calibrate; adds a scenario")
    args = parser.parse_args(argv)

    seeds = list(range(args.seeds))
    reference_ns = reference_loop_ns()
    all_scenarios = scenarios(args.duration)
    if args.calibration:
        fitted = json.loads(args.calibration.read_text(encoding="utf-8"))
        all_scenarios.append(calibrated_scenario(fitted, args.duration))
    strats = strategies(AgentConfig())
    records = run_grid(all_scenarios, strats, seeds, workers=args.workers)
    # Latency is timed separately on one process, so parallel workers do not inflate it.
    timed = [s for s in all_scenarios if s.name in LATENCY_SCENARIOS]
    latency = latency_rows(run_grid(timed, strats, seeds[:LATENCY_SEEDS], workers=1))
    rows = summary_rows(records)
    paired = paired_rows(records, treatment="as_toxicity_filter", control="as_no_filter")
    env = environment(seeds, args.duration, args.workers, reference_ns)
    report = markdown(rows, paired, latency, env)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.md").write_text(report, encoding="utf-8")
    (args.out / "runs.json").write_text(json.dumps(records_json(records), indent=2), encoding="utf-8")
    print(report)

    violations = sum(r.metrics.violations for r in records)
    if violations:
        print(f"FAIL: {violations} invariant violations", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
