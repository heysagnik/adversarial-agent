from collections.abc import Callable
from dataclasses import dataclass, replace

from mm.agent import MarketMakerAgent
from mm.core.config import AgentConfig
from mm.eval.metrics import RunMetrics, run_metrics
from mm.eval.scenarios import Scenario
from mm.sim.simulator import SimResult, Simulator
from mm.strategy.quoter import AvellanedaStoikovQuoter, FixedSpreadQuoter, Quoter


@dataclass(frozen=True)
class Strategy:
    name: str
    config: AgentConfig
    make_quoter: Callable[[AgentConfig], Quoter]


def strategies(base: AgentConfig) -> list[Strategy]:
    no_filter = replace(base, strategy=replace(base.strategy, toxicity_enabled=False))
    return [
        Strategy("fixed_spread", base, lambda c: FixedSpreadQuoter(c.strategy)),
        Strategy("as_no_filter", no_filter, lambda c: AvellanedaStoikovQuoter(c.strategy)),
        Strategy("as_toxicity_filter", base, lambda c: AvellanedaStoikovQuoter(c.strategy)),
    ]


@dataclass(frozen=True)
class RunRecord:
    scenario: Scenario
    strategy: str
    seed: int
    metrics: RunMetrics
    decision_ns: tuple[int, ...]


def simulate(scenario: Scenario, strategy: Strategy, seed: int) -> tuple[SimResult, MarketMakerAgent]:
    cfg = strategy.config
    sim = Simulator(
        scenario.sim, cfg.risk, cfg.fees, seed,
        lambda clock: MarketMakerAgent(cfg, strategy.make_quoter(cfg), clock),
    )
    result = sim.run()
    return result, sim.agent


def run_grid(scenarios: list[Scenario], strats: list[Strategy], seeds: list[int]) -> list[RunRecord]:
    records = []
    for scenario in scenarios:
        for strategy in strats:
            for seed in seeds:
                result, agent = simulate(scenario, strategy, seed)
                records.append(RunRecord(scenario, strategy.name, seed, run_metrics(result, agent), result.decision_ns))
    return records
