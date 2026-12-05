import io
import json
import re
import unittest

from adversarial_agent.core.config import AgentConfig
from adversarial_agent.core.types import Side
from adversarial_agent.eval.experiment import find, simulate, strategies
from adversarial_agent.eval.scenarios import scenarios
from adversarial_agent.sim.exchange import Execution
from adversarial_agent.sim.simulator import Snapshot
from adversarial_agent.view.replay import build_trace, render_html
from adversarial_agent.view.watch import PacedPrinter, format_line, inventory_bar


def snapshot(ts: int, fills=()) -> Snapshot:
    return Snapshot(ts, "calm", 10_000.0, 9_998, 10_002, 9_999, 10_001, 3, 250, tuple(fills))


def execution(fill_id: int, side: Side) -> Execution:
    return Execution("agent", 1, fill_id, side, 10_001, 2, 0)


class WatchTest(unittest.TestCase):
    def test_inventory_bar_direction_and_saturation(self) -> None:
        self.assertIn("|#####     ]", inventory_bar(50, 100))
        self.assertIn("[     #####|", inventory_bar(-50, 100))
        self.assertIn("|##########]", inventory_bar(500, 100))

    def test_line_shows_prices_in_units_and_fills(self) -> None:
        line = format_line(snapshot(1_500_000), 100, [execution(1, Side.BUY), execution(2, Side.SELL)])
        self.assertIn("1.5s", line)
        self.assertIn("99.98/100.02", line)
        self.assertIn("+2.50", line)
        self.assertIn("B2@100.01 S2@100.01", line)

    def test_printer_paces_and_keeps_fills_from_skipped_ticks(self) -> None:
        out, sleeps, now = io.StringIO(), [], [0.0]
        printer = PacedPrinter(out, 100, speed=2.0, every=2, sleep=sleeps.append, clock=lambda: now[0])
        printer(snapshot(100_000, [execution(1, Side.BUY)]))
        printer(snapshot(200_000))
        printer(snapshot(300_000))
        printer(snapshot(400_000, [execution(2, Side.SELL)]))
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("B2@", lines[1])
        self.assertIn("S2@", lines[2])
        self.assertNotIn("B2@", lines[2])
        # Due times count from simulated zero: 0.2 s and 0.4 s of sim time at 2x speed.
        self.assertEqual([round(s, 9) for s in sleeps], [0.1, 0.2])


class ReplayTest(unittest.TestCase):
    def test_trace_matches_run_and_embeds_safely(self) -> None:
        config = AgentConfig()
        scenario = find(scenarios(5.0), "regime_switching", "scenario")
        strategy = find(strategies(config), "as_toxicity_filter", "strategy")
        snaps: list[Snapshot] = []
        result, _ = simulate(scenario, strategy, 0, on_snapshot=snaps.append)
        trace = build_trace(snaps, result, scenario, strategy.name, 0, 100, None)
        series = ["t", "regime", "value", "bid", "ask", "agent_bid", "agent_ask", "position", "pnl"]
        self.assertEqual({len(trace[k]) for k in series}, {len(snaps)})
        self.assertEqual(sum(f[3] for f in trace["fills"]),
                         sum(e.qty for s in snaps for e in s.new_fills))
        trace["meta"]["scenario"] = "</script><b>"
        html = render_html(trace)
        self.assertNotIn("__TRACE__", html)
        embedded = re.search(r'<script id="trace" type="application/json">(.*?)</script>', html, re.S).group(1)
        self.assertEqual(json.loads(embedded)["meta"]["scenario"], "</script><b>")

    def test_unknown_names_list_the_choices(self) -> None:
        with self.assertRaisesRegex(ValueError, "noise"):
            find(scenarios(5.0), "nope", "scenario")


if __name__ == "__main__":
    unittest.main()
