from dataclasses import dataclass, replace

from adversarial_agent.agent import MarketMakerAgent
from adversarial_agent.book.own_orders import OrderState
from adversarial_agent.core.actions import Action
from adversarial_agent.core.config import AgentConfig, BotMix, RiskConfig, SimConfig
from adversarial_agent.core.events import Event
from adversarial_agent.sim.simulator import SimResult, Simulator
from adversarial_agent.strategy.quoter import AvellanedaStoikovQuoter

MIXED = BotMix(noise_rate=5, informed_rate=2, momentum_rate=1, spoof_rate=0.5)


class ManualClock:
    def __init__(self) -> None:
        self.now = 0

    def __call__(self) -> int:
        return self.now


@dataclass(frozen=True)
class LogEntry:
    ts: int
    event: Event
    actions: list[Action]
    halted: bool
    kill_reason: str | None
    uncancelled_orders: int


class RecordingAgent:
    """Wraps an agent and snapshots its risk state after every event."""

    def __init__(self, inner: MarketMakerAgent, clock) -> None:
        self.inner = inner
        self._clock = clock
        self.log: list[LogEntry] = []

    def on_event(self, event: Event) -> list[Action]:
        actions = self.inner.on_event(event)
        uncancelled = sum(o.state is not OrderState.PENDING_CANCEL for o in self.inner.orders.all())
        monitor = self.inner.monitor
        self.log.append(LogEntry(self._clock(), event, actions, monitor.halted, monitor.kill_reason, uncancelled))
        return actions


def make_agent(config: AgentConfig, clock) -> MarketMakerAgent:
    return MarketMakerAgent(config, AvellanedaStoikovQuoter(config.strategy), clock)


def run_sim(
    sim: SimConfig, config: AgentConfig, seed: int, record: bool = False
) -> tuple[SimResult, MarketMakerAgent | RecordingAgent]:
    def factory(clock):
        agent = make_agent(config, clock)
        return RecordingAgent(agent, clock) if record else agent

    simulator = Simulator(sim, config.risk, config.fees, seed, factory, wall_clock_ns=lambda: 0)
    return simulator.run(), simulator.agent


def tight_config(limit: int = 10) -> AgentConfig:
    base = AgentConfig()
    return replace(base, risk=RiskConfig(position_limit=limit))
