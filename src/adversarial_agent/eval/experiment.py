import os
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace

from adversarial_agent.agent import MarketMakerAgent
from adversarial_agent.core.config import AgentConfig
from adversarial_agent.eval.metrics import RunMetrics, run_metrics
from adversarial_agent.eval.scenarios import Scenario
from adversarial_agent.sim.simulator import SimResult, Simulator, Snapshot
from adversarial_agent.core.config import StrategyConfig
from adversarial_agent.strategy.quoter import AvellanedaStoikovQuoter, FixedSpreadQuoter, Quoter


@dataclass(frozen=True)
class Strategy:
    name: str
    config: AgentConfig
    quoter: Callable[[StrategyConfig], Quoter]  # a class, so a Strategy can be sent to worker processes


def strategies(base: AgentConfig) -> list[Strategy]:
    no_filter = replace(base, strategy=replace(base.strategy, toxicity_enabled=False))
    # The baseline stays a plain fixed spread: none of the agent's placement logic.
    fixed = replace(
        base,
        strategy=replace(base.strategy, improve_min_edge_ticks=None, requote_tolerance_ticks=0),
        risk=replace(base.risk, pause_loss=0),
    )
    return [
        Strategy("fixed_spread", fixed, FixedSpreadQuoter),
        Strategy("as_no_filter", no_filter, AvellanedaStoikovQuoter),
        Strategy("as_toxicity_filter", base, AvellanedaStoikovQuoter),
    ]


@dataclass(frozen=True)
class RunRecord:
    scenario: Scenario
    strategy: str
    seed: int
    metrics: RunMetrics
    decision_ns: tuple[int, ...]


def simulate(
    scenario: Scenario,
    strategy: Strategy,
    seed: int,
    on_snapshot: Callable[[Snapshot], None] | None = None,
) -> tuple[SimResult, MarketMakerAgent]:
    cfg = strategy.config
    sim = Simulator(
        scenario.sim, cfg.risk, cfg.fees, seed,
        lambda clock: MarketMakerAgent(cfg, strategy.quoter(cfg.strategy), clock),
        on_snapshot=on_snapshot,
    )
    result = sim.run()
    return result, sim.agent


def _run_one(job: tuple[Scenario, Strategy, int]) -> RunRecord:
    scenario, strategy, seed = job
    result, agent = simulate(scenario, strategy, seed)
    return RunRecord(scenario, strategy.name, seed, run_metrics(result, agent), result.decision_ns)


def run_grid(
    scenarios: list[Scenario], strats: list[Strategy], seeds: list[int], workers: int | None = None
) -> list[RunRecord]:
    """Runs every combination. Runs are independent and seeded, so running them in
    parallel processes gives exactly the same records, in the same order, as serially."""
    jobs = [(scenario, strategy, seed) for scenario in scenarios for strategy in strats for seed in seeds]
    workers = workers if workers is not None else min(len(jobs), os.cpu_count() or 1)
    if workers <= 1:
        return [_run_one(job) for job in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run_one, jobs, chunksize=max(1, len(jobs) // (4 * workers))))


def find(items: list, name: str, kind: str):
    """Looks up a scenario or strategy by name, listing the valid names on failure."""
    for item in items:
        if item.name == name:
            return item
    raise ValueError(f"unknown {kind} {name!r}; choose from {', '.join(i.name for i in items)}")
