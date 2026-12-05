"""Regime timelines, volatility per regime and news jumps."""

import random
import statistics
import unittest
from dataclasses import replace

from adversarial_agent.core.config import US_PER_S, Regime, RegimeConfig, SimConfig
from adversarial_agent.eval.scenarios import CYCLE
from adversarial_agent.sim.regimes import build_timeline, fundamental_path

END_US = 600 * US_PER_S


class RegimeTest(unittest.TestCase):
    def test_timeline_switches_and_is_deterministic(self) -> None:
        first = build_timeline(CYCLE, END_US, random.Random(1))
        second = build_timeline(CYCLE, END_US, random.Random(1))
        self.assertEqual(first, second)
        self.assertGreater(len(first.starts), 10)
        self.assertEqual({r.name for r in first.regimes}, {r.name for r in CYCLE.regimes})
        for a, b in zip(first.regimes, first.regimes[1:]):
            self.assertIsNot(a, b)

    def test_volatile_regime_moves_more(self) -> None:
        calm, wild = Regime("calm", vol_multiplier=0.5), Regime("wild", vol_multiplier=3.0)
        sim = SimConfig(regimes=RegimeConfig(regimes=(calm, wild)))
        timeline = build_timeline(sim.regimes, END_US, random.Random(2))
        path = fundamental_path(sim, timeline, END_US, random.Random(3))
        moves = {"calm": [], "wild": []}
        for i in range(len(path) - 1):
            moves[timeline.at(i * sim.fundamental_step_us).name].append(path[i + 1] - path[i])
        self.assertGreater(statistics.pstdev(moves["wild"]), 4 * statistics.pstdev(moves["calm"]))

    def test_news_jumps_fatten_tails(self) -> None:
        plain = SimConfig()
        jumpy = replace(plain, regimes=RegimeConfig(jump_rate_per_s=1.0, jump_sd_ticks=20.0))
        timeline = build_timeline(plain.regimes, END_US, random.Random(0))
        base = fundamental_path(plain, timeline, END_US, random.Random(4))
        shocked = fundamental_path(jumpy, timeline, END_US, random.Random(4))
        largest = lambda p: max(abs(b - a) for a, b in zip(p, p[1:]))
        self.assertGreater(largest(shocked), 5 * largest(base))

    def test_regime_needs_positive_parameters(self) -> None:
        with self.assertRaises(ValueError):
            Regime("dead", informed_multiplier=0.0)

if __name__ == "__main__":
    unittest.main()
