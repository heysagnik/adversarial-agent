"""Streams one simulation to the terminal while it runs, paced so it can be followed.

    PYTHONPATH=src python -m adversarial_agent.view.watch --scenario adaptive_adversaries --speed 5
"""

import argparse
import sys
import time
from collections.abc import Callable
from typing import TextIO

from adversarial_agent.core.config import US_PER_S, AgentConfig
from adversarial_agent.core.types import Side
from adversarial_agent.eval.experiment import find, simulate, strategies
from adversarial_agent.eval.scenarios import scenarios
from adversarial_agent.sim.exchange import Execution
from adversarial_agent.sim.simulator import Snapshot

TICKS_PER_UNIT = 100
BAR_HALF_WIDTH = 10
MAX_FILLS_SHOWN = 3
HEADER = f"{'time':>7}  {'regime':<12} {'value':>8}  {'market':>15}  {'agent':>15}  {'inventory':<27} {'pnl':>8}  fills"


def _price(ticks: float | None) -> str:
    return "-" if ticks is None else f"{ticks / TICKS_PER_UNIT:.2f}"


def inventory_bar(position: int, limit: int) -> str:
    """Centred bar: left of '|' is short, right is long, full width is the limit."""
    filled = min(BAR_HALF_WIDTH, round(abs(position) / limit * BAR_HALF_WIDTH))
    left = " " * (BAR_HALF_WIDTH - filled) + "#" * filled if position < 0 else " " * BAR_HALF_WIDTH
    right = "#" * filled + " " * (BAR_HALF_WIDTH - filled) if position > 0 else " " * BAR_HALF_WIDTH
    return f"[{left}|{right}] {position:+4d}"


def format_line(snap: Snapshot, limit: int, fills_since_last: list[Execution]) -> str:
    fills = " ".join(
        f"{'B' if f.side is Side.BUY else 'S'}{f.qty}@{_price(f.px)}" for f in fills_since_last[:MAX_FILLS_SHOWN]
    )
    if len(fills_since_last) > MAX_FILLS_SHOWN:
        fills += f" +{len(fills_since_last) - MAX_FILLS_SHOWN}"
    market = f"{_price(snap.bid_px)}/{_price(snap.ask_px)}"
    agent = f"{_price(snap.agent_bid_px)}/{_price(snap.agent_ask_px)}"
    return (
        f"{snap.ts / US_PER_S:6.1f}s  {snap.regime:<12} {_price(snap.fundamental):>8}  {market:>15}  {agent:>15}  "
        f"{inventory_bar(snap.position, limit):<27} {snap.equity / TICKS_PER_UNIT:+8.2f}  {fills}"
    )


class PacedPrinter:
    """Prints every `every`-th snapshot, sleeping so simulated time runs `speed` times
    faster than wall time. Fills from skipped snapshots are carried to the next printed
    line. Clock and sleep are injected for testing."""

    def __init__(self, out: TextIO, limit: int, speed: float, every: int,
                 sleep: Callable[[float], None], clock: Callable[[], float]) -> None:
        self._out = out
        self._limit = limit
        self._speed = speed
        self._every = every
        self._sleep = sleep
        self._clock = clock
        self._count = 0
        self._start: float | None = None
        self._unprinted_fills: list[Execution] = []

    def __call__(self, snap: Snapshot) -> None:
        self._count += 1
        self._unprinted_fills.extend(snap.new_fills)
        if self._count % self._every:
            return
        if self._start is None:
            self._start = self._clock()
            print(HEADER, file=self._out)
        due = self._start + snap.ts / US_PER_S / self._speed
        wait = due - self._clock()
        if wait > 0:
            self._sleep(wait)
        print(format_line(snap, self._limit, self._unprinted_fills), file=self._out, flush=True)
        self._unprinted_fills = []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent.view.watch", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", default="regime_switching")
    parser.add_argument("--strategy", default="as_toxicity_filter")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duration", type=float, default=30.0)
    parser.add_argument("--speed", type=float, default=5.0, help="simulated seconds per wall second")
    parser.add_argument("--every", type=int, default=2, help="print every Nth 100 ms tick")
    args = parser.parse_args(argv)

    config = AgentConfig()
    scenario = find(scenarios(args.duration), args.scenario, "scenario")
    strategy = find(strategies(config), args.strategy, "strategy")
    printer = PacedPrinter(sys.stdout, config.risk.position_limit, args.speed, args.every,
                           time.sleep, time.monotonic)
    result, agent = simulate(scenario, strategy, args.seed, on_snapshot=printer)
    print(
        f"\nfinal pnl after flattening {result.final_pnl / TICKS_PER_UNIT:+.2f}  fills {len(result.agent_executions)}  "
        f"violations {len(result.invariant_violations)}  kill switch {agent.monitor.kill_reason or 'not tripped'}"
    )
    return 1 if result.invariant_violations else 0


if __name__ == "__main__":
    sys.exit(main())
