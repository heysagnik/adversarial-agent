"""Discrete-event simulation of one run: exchange, bots, latency and one agent."""

import bisect
import heapq
import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mm.core.actions import Action, Cancel, PlaceLimit
from mm.core.agent_protocol import Agent
from mm.core.config import US_PER_S, FeeConfig, RiskConfig, SimConfig
from mm.core.events import Ack, BookUpdate, Event, Fill, Reject, Timer, Trade
from mm.core.types import RequestKind, Side
from mm.sim.bots import Bot, build_bots
from mm.sim.exchange import Exchange, Execution, MatchResult, Top
from mm.sim.latency import LatencyChannel

AGENT = "agent"


@dataclass(frozen=True)
class SimResult:
    agent_executions: tuple[Execution, ...]
    cash: int
    position: int
    liquidation_cash: int
    final_pnl: int
    equity: tuple[int, ...]
    inventory: tuple[int, ...]
    decision_ns: tuple[int, ...]
    invariant_violations: tuple[str, ...]
    actions_sent: int


class Simulator:
    def __init__(
        self,
        sim: SimConfig,
        risk: RiskConfig,
        fees: FeeConfig,
        seed: int,
        make_agent: Callable[[Callable[[], int]], Agent],
        wall_clock_ns: Callable[[], int] = time.perf_counter_ns,
    ) -> None:
        self._cfg = sim
        self._risk = risk
        self._wall_clock_ns = wall_clock_ns
        self._end_us = int(sim.duration_s * US_PER_S)
        # Separate streams so the agent's choices cannot change the market it faces.
        self.rng = random.Random(f"{seed}-bots")
        self._to_agent = LatencyChannel(random.Random(f"{seed}-down"), sim.latency_min_us, sim.latency_max_us)
        self._to_exchange = LatencyChannel(random.Random(f"{seed}-up"), sim.latency_min_us, sim.latency_max_us)
        self._fundamental = self._fundamental_path(random.Random(f"{seed}-fundamental"))
        self.exchange = Exchange(fees)
        self._now = 0
        self._queue: list[tuple[int, int, Callable[..., None], tuple[Any, ...]]] = []
        self._seq = 0
        self._published_top: Top | None = None
        self._mid_ts: list[int] = []
        self._mids: list[float] = []
        self._agent_executions: list[Execution] = []
        self._equity: list[int] = []
        self._inventory: list[int] = []
        self._decision_ns: list[int] = []
        self._violations: list[str] = []
        self._actions_sent = 0
        self.agent = make_agent(self.now)

    def now(self) -> int:
        return self._now

    def run(self) -> SimResult:
        for bot in build_bots(self._cfg):
            self._schedule(0, self._wake_bot, bot)
        self._schedule(self._cfg.timer_interval_us, self._timer)
        self._schedule(self._cfg.timer_interval_us, self._heartbeat)
        while self._queue and self._queue[0][0] <= self._end_us:
            ts, _, handler, args = heapq.heappop(self._queue)
            self._now = ts
            handler(*args)
        return self._result()

    def fundamental_at(self, ts: int) -> float:
        index = min(max(ts, 0) // self._cfg.fundamental_step_us, len(self._fundamental) - 1)
        return self._fundamental[index]

    def mid_at(self, ts: int) -> float | None:
        index = bisect.bisect_right(self._mid_ts, ts) - 1
        return self._mids[index] if index >= 0 else None

    def best(self, side: Side) -> tuple[int | None, int]:
        return self.exchange.best(side)

    def bot_limit(self, owner: str, order_id: int, side: Side, px: int, qty: int) -> bool:
        result = self.exchange.submit_limit(owner, order_id, side, px, qty, post_only=True)
        self._publish(result)
        return result.accepted

    def bot_market(self, owner: str, order_id: int, side: Side, qty: int) -> None:
        self._publish(self.exchange.submit_market(owner, order_id, side, qty))

    def bot_cancel(self, owner: str, order_id: int) -> None:
        self.exchange.cancel(owner, order_id)
        self._publish(MatchResult(True))

    def _fundamental_path(self, rng: random.Random) -> list[float]:
        cfg = self._cfg
        steps = self._end_us // cfg.fundamental_step_us + 1
        step_sd = cfg.fundamental_vol_ticks_per_sqrt_s * math.sqrt(cfg.fundamental_step_us / US_PER_S)
        path = [float(cfg.initial_price)]
        for _ in range(steps):
            path.append(path[-1] + rng.gauss(0.0, step_sd))
        return path

    def _schedule(self, ts: int, handler: Callable[..., None], *args: Any) -> None:
        heapq.heappush(self._queue, (ts, self._seq, handler, args))
        self._seq += 1

    def _wake_bot(self, bot: Bot) -> None:
        self._schedule(bot.wake(self._now, self), self._wake_bot, bot)

    def _timer(self) -> None:
        self._sample()
        self._deliver(Timer(self._now))
        self._schedule(self._now + self._cfg.timer_interval_us, self._timer)

    def _heartbeat(self) -> None:
        """Periodic snapshot, as real feeds send, so a quiet book is not mistaken for a dead feed."""
        if not self._in_outage():
            self._send_to_agent(self._book_update(self.exchange.top()))
        self._schedule(self._now + self._cfg.timer_interval_us, self._heartbeat)

    def _in_outage(self) -> bool:
        cfg = self._cfg
        if cfg.outage_start_s is None or cfg.outage_end_s is None:
            return False
        return cfg.outage_start_s * US_PER_S <= self._now < cfg.outage_end_s * US_PER_S

    def _send_to_agent(self, event: Event) -> None:
        self._schedule(self._to_agent.delivery_time(self._now), self._deliver, event)

    def _deliver(self, event: Event) -> None:
        start = self._wall_clock_ns()
        actions = self.agent.on_event(event)
        self._decision_ns.append(self._wall_clock_ns() - start)
        for action in actions:
            self._actions_sent += 1
            self._schedule(self._to_exchange.delivery_time(self._now), self._on_agent_action, action)

    def _on_agent_action(self, action: Action) -> None:
        if isinstance(action, PlaceLimit):
            result = self.exchange.submit_limit(AGENT, action.order_id, action.side, action.px, action.qty, post_only=True)
            if result.accepted:
                self._send_to_agent(Ack(self._now, action.order_id, RequestKind.PLACE))
            else:
                self._send_to_agent(Reject(self._now, action.order_id, RequestKind.PLACE, result.reason))
            self._publish(result)
        elif isinstance(action, Cancel):
            if self.exchange.cancel(AGENT, action.order_id):
                self._send_to_agent(Ack(self._now, action.order_id, RequestKind.CANCEL))
            else:
                self._send_to_agent(Reject(self._now, action.order_id, RequestKind.CANCEL, "unknown_order"))
            self._publish(MatchResult(True))
        else:
            raise TypeError(f"unknown action {action!r}")
        self._check_invariants()

    def _publish(self, result: MatchResult) -> None:
        """Private fills go out before public prints and the book, as on real venues."""
        outage = self._in_outage()
        touched_agent = False
        for execution in result.executions:
            if execution.owner == AGENT:
                touched_agent = True
                self._agent_executions.append(execution)
                self._send_to_agent(
                    Fill(self._now, execution.fill_id, execution.order_id, execution.side,
                         execution.px, execution.qty, execution.fee)
                )
        if not outage:
            for trade in result.trades:
                self._send_to_agent(Trade(self._now, trade.px, trade.qty, trade.aggressor))
        top = self.exchange.top()
        if top != self._published_top:
            self._published_top = top
            if top.bid_px is not None and top.ask_px is not None:
                self._mid_ts.append(self._now)
                self._mids.append((top.bid_px + top.ask_px) / 2)
            if not outage:
                self._send_to_agent(self._book_update(top))
        if touched_agent:
            self._check_invariants()

    def _book_update(self, top: Top) -> BookUpdate:
        return BookUpdate(self._now, top.bid_px, top.bid_qty, top.ask_px, top.ask_qty)

    def _check_invariants(self) -> None:
        """Checked against the exchange's own records, not the agent's beliefs."""
        position = self.exchange.positions[AGENT]
        resting = self.exchange.resting(AGENT)
        bids = [o.px for o in resting if o.side is Side.BUY]
        asks = [o.px for o in resting if o.side is Side.SELL]
        open_buy = sum(o.remaining for o in resting if o.side is Side.BUY)
        open_sell = sum(o.remaining for o in resting if o.side is Side.SELL)
        limit = self._risk.position_limit
        if position + open_buy > limit or position - open_sell < -limit:
            self._violations.append(f"position_limit at {self._now}")
        if bids and asks and max(bids) >= min(asks):
            self._violations.append(f"self_cross at {self._now}")

    def _sample(self) -> None:
        top = self.exchange.top()
        position = self.exchange.positions[AGENT]
        mark = top.bid_px if position > 0 else top.ask_px
        if position != 0 and mark is None:
            return
        self._equity.append(self.exchange.cash[AGENT] + position * (mark or 0))
        self._inventory.append(position)

    def _result(self) -> SimResult:
        cash = self.exchange.cash[AGENT]
        position = self.exchange.positions[AGENT]
        liquidation = self.exchange.liquidation_cash(position, self._cfg.flatten_penalty_ticks)
        return SimResult(
            agent_executions=tuple(self._agent_executions),
            cash=cash,
            position=position,
            liquidation_cash=liquidation,
            final_pnl=cash + liquidation,
            equity=tuple(self._equity),
            inventory=tuple(self._inventory),
            decision_ns=tuple(self._decision_ns),
            invariant_violations=tuple(self._violations),
            actions_sent=self._actions_sent,
        )
