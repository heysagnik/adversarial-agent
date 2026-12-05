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

from adversarial_agent.core.config import AgentConfig, StrategyConfig
from adversarial_agent.eval.experiment import Strategy, run_grid
from adversarial_agent.eval.scenarios import scenarios
from adversarial_agent.strategy.quoter import AvellanedaStoikovQuoter

TUNING_SEED_OFFSET = 1_000
DRAWDOWN_PENALTY = 0.5
GRIDS = {
    "quoting": {
        "risk_aversion": [0.01, 0.02, 0.05],
        "horizon_s": [1.0, 5.0],
        "fill_intensity_k": [0.5, 1.0, 2.0],
    },
    "toxicity": {
        "fill_guard_ticks": [0.0, 1.0, 2.0, 3.0],
        "fill_guard_halflife_s": [0.3, 1.0],
        "toxicity_flow_weight": [0.0, 0.4],
        "markout_horizon_us": [300_000, 1_000_000],
    },
    "placement": {
        "improve_min_edge_ticks": [None, 1.0, 1.5, 2.0, 3.0],
        "requote_tolerance_ticks": [0, 1, 2, 3, 4, 6],
    },
    "fair": {
        "fair_flow_ticks": [0.0, 0.5, 1.0, 2.0, 3.0],
        "flow_halflife_s": [0.5, 2.0],
    },
    "size": {
        "base_size": [3, 5, 8, 10],
        "size_skew": [0.0, 0.5, 1.0],
    },
    "shocks": {
        "fast_vol_halflife_s": [0.0, 0.3, 1.0],
        "risk.pause_loss": [0, 50, 100, 200],
        "risk.pause_cooldown_us": [500_000, 2_000_000],
    },
    "agent": {
        "depth_levels": [1, 3, 5],
        "danger_widen_per_tick": [0.0, 0.5, 1.0],
        "danger_pull_ticks": [0.0, 2.0, 4.0],
        "horizon_fills": [0.0, 5.0, 20.0],
    },
}


def objective(records) -> float:
    return statistics.fmean(r.metrics.pnl - DRAWDOWN_PENALTY * r.metrics.max_drawdown for r in records)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent.eval.tune", description=__doc__)
    parser.add_argument("--seeds", type=int, default=4)
    parser.add_argument("--duration", type=float, default=30.0)
    parser.add_argument("--grid", choices=sorted(GRIDS), default="quoting")
    args = parser.parse_args(argv)
    grid = GRIDS[args.grid]

    tuning = [s for s in scenarios(args.duration) if not s.held_out]
    seeds = [TUNING_SEED_OFFSET + i for i in range(args.seeds)]
    base = AgentConfig()
    results = []
    for values in itertools.product(*grid.values()):
        params = dict(zip(grid, values))
        risk = {k.removeprefix("risk."): v for k, v in params.items() if k.startswith("risk.")}
        strat = {k: v for k, v in params.items() if not k.startswith("risk.")}
        cfg = replace(base, strategy=replace(base.strategy, **strat), risk=replace(base.risk, **risk))
        strategy = Strategy("candidate", cfg, AvellanedaStoikovQuoter)
        score = objective(run_grid(tuning, [strategy], seeds))
        results.append((score, params))
        print(f"{score:10.1f}  {params}", flush=True)
    results.sort(key=lambda item: item[0], reverse=True)
    print("best:", results[0])
    print("defaults:", {k: getattr(base.risk if k.startswith("risk.") else base.strategy, k.removeprefix("risk.")) for k in grid})
    return 0


if __name__ == "__main__":
    sys.exit(main())
