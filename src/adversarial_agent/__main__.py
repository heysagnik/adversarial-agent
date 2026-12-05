"""Runs every scenario and strategy over the seeds and writes the report to --out."""

import argparse
import json
import sys
from pathlib import Path

from adversarial_agent.core.config import AgentConfig
from adversarial_agent.eval.experiment import run_grid, strategies
from adversarial_agent.eval.report import environment, latency_rows, markdown, records_json, summary_rows
from adversarial_agent.eval.scenarios import scenarios


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent", description=__doc__)
    parser.add_argument("--seeds", type=int, default=8)
    parser.add_argument("--duration", type=float, default=30.0, help="simulated seconds per run")
    parser.add_argument("--out", type=Path, default=Path("out"))
    args = parser.parse_args(argv)

    seeds = list(range(args.seeds))
    records = run_grid(scenarios(args.duration), strategies(AgentConfig()), seeds)
    rows = summary_rows(records)
    latency = latency_rows(records)
    env = environment(seeds, args.duration)
    report = markdown(rows, latency, env)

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
