"""Whole simulated runs: price impact, adversaries in changing regimes and the snapshot stream."""

import unittest
from dataclasses import replace

from adversarial_agent.core.config import US_PER_S, BotMix, SimConfig
from adversarial_agent.eval.scenarios import CYCLE
from adversarial_agent.sim.simulator import Simulator
from tests.helpers import make_agent, run_sim, tight_config


def run(sim_cfg: SimConfig, seed: int = 2) -> Simulator:
    config = tight_config(20)
    simulator = Simulator(sim_cfg, config.risk, config.fees, seed, lambda c: make_agent(config, c), wall_clock_ns=lambda: 0)
    simulator.run()
    return simulator


class DynamicSimulationTest(unittest.TestCase):
    def test_trades_move_the_true_value_only_with_impact(self) -> None:
        flow = SimConfig(duration_s=5, bots=BotMix(noise_rate=20), competitor=False)
        end = 5 * US_PER_S
        without = run(replace(flow, impact_ticks_per_lot=0.0))
        with_impact = run(replace(flow, impact_ticks_per_lot=1.0))
        self.assertNotEqual(with_impact.fundamental_at(end), without.fundamental_at(end))
        self.assertEqual(without.fundamental_at(end), run(replace(flow, impact_ticks_per_lot=0.0)).fundamental_at(end))

    def test_invariants_hold_against_adaptive_adversaries_in_regimes(self) -> None:
        sim = SimConfig(duration_s=20, regimes=CYCLE,
                        bots=BotMix(noise_rate=4, sniper_rate=5, adaptive_spoof_rate=3, informed_rate=2))
        for seed in range(3):
            with self.subTest(seed=seed):
                result, _ = run_sim(sim, tight_config(10), seed)
                self.assertEqual(result.invariant_violations, ())
                self.assertGreater(len(result.agent_executions), 0)

    def test_snapshots_cover_every_tick_and_every_fill(self) -> None:
        sim = SimConfig(duration_s=10, regimes=CYCLE, bots=BotMix(noise_rate=5, informed_rate=2))
        config = tight_config(20)
        snapshots = []
        simulator = Simulator(sim, config.risk, config.fees, 5, lambda c: make_agent(config, c),
                              wall_clock_ns=lambda: 0, on_snapshot=snapshots.append)
        result = simulator.run()
        self.assertEqual(len(snapshots), len(result.equity))
        self.assertEqual([s.equity for s in snapshots], list(result.equity))
        streamed = [f for s in snapshots for f in s.new_fills]
        self.assertEqual(streamed, list(result.agent_executions[: len(streamed)]))
        for snap in snapshots:
            self.assertEqual(snap.regime, simulator.timeline.at(snap.ts).name)
            if snap.agent_bid_px is not None and snap.agent_ask_px is not None:
                self.assertLess(snap.agent_bid_px, snap.agent_ask_px)

if __name__ == "__main__":
    unittest.main()
