"""Grid search over strategy parameters on tuning scenarios only.

Uses seeds disjoint from the report's, never the held-out scenarios. The objective is
mean PnL minus half the mean max drawdown, both in tick-lots, so a candidate cannot win
by taking risk the drawdown limit would punish. Run manually; it is not part of `make run`.
"""

import argparse
import itertools
import statistics
import sys
from dataclasses import replace

from mm.core.config import AgentConfig, StrategyConfig
from mm.eval.experiment import Strategy, run_grid
from mm.eval.scenarios import scenarios
from mm.strategy.quoter import AvellanedaStoikovQuoter

TUNING_SEED_OFFSET = 1_000
DRAWDOWN_PENALTY = 0.5
GRID = {
    "risk_aversion": [0.01, 0.02, 0.05],
    "horizon_s": [1.0, 5.0],
    "fill_intensity_k": [0.3, 0.5, 1.0],
    "toxicity_pull_threshold": [0.6, 0.8],
}


def objective(records) -> float:
    return statistics.fmean(r.metrics.pnl - DRAWDOWN_PENALTY * r.metrics.max_drawdown for r in records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mm.eval.tune", description=__doc__)
    parser.add_argument("--seeds", type=int, default=4)
    parser.add_argument("--duration", type=float, default=30.0)
    args = parser.parse_args(argv)

    tuning = [s for s in scenarios(args.duration) if not s.held_out]
    seeds = [TUNING_SEED_OFFSET + i for i in range(args.seeds)]
    base = AgentConfig()
    results = []
    for values in itertools.product(*GRID.values()):
        params = dict(zip(GRID, values))
        cfg = replace(base, strategy=replace(base.strategy, **params))
        strategy = Strategy("candidate", cfg, lambda c: AvellanedaStoikovQuoter(c.strategy))
        score = objective(run_grid(tuning, [strategy], seeds))
        results.append((score, params))
        print(f"{score:10.1f}  {params}", flush=True)
    results.sort(key=lambda item: item[0], reverse=True)
    print("best:", results[0])
    print("defaults:", {k: getattr(StrategyConfig(), k) for k in GRID})
    return 0


if __name__ == "__main__":
    sys.exit(main())
