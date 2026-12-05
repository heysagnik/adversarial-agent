"""Calibration recovers the parameters of a market it did not see being built."""

import csv
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from adversarial_agent.core.config import BotMix, SimConfig
from adversarial_agent.core.events import Trade
from adversarial_agent.eval.calibrate import TradeRow, calibrate, read_trades, tick_size
from adversarial_agent.eval.scenarios import calibrated_scenario
from tests.helpers import run_sim, tight_config

TICK = 0.01


def simulated_trades(sim: SimConfig, seed: int) -> list[TradeRow]:
    """The public prints of a simulated run, as a real data vendor would provide them."""
    _, agent = run_sim(sim, tight_config(20), seed, record=True)
    return [
        TradeRow(e.event.ts / 1e6, e.event.px * TICK, e.event.qty, "buy" if e.event.aggressor.sign > 0 else "sell")
        for e in agent.log if isinstance(e.event, Trade)
    ]


class CalibrationTest(unittest.TestCase):
    def test_tick_size_is_the_common_step(self) -> None:
        self.assertAlmostEqual(tick_size([100.00, 100.05, 100.15, 100.10]), 0.05)
        with self.assertRaises(ValueError):
            tick_size([5.0, 5.0])

    def test_round_trip_recovers_rate_size_and_volatility(self) -> None:
        truth = SimConfig(duration_s=600, bots=BotMix(noise_rate=6), noise_max_qty=7, competitor=False,
                          fundamental_vol_ticks_per_sqrt_s=2.0, impact_ticks_per_lot=0.0)
        fitted = calibrate(simulated_trades(truth, seed=3), bin_s=10.0)
        self.assertAlmostEqual(fitted["tick_size"], TICK)
        self.assertAlmostEqual(fitted["order_rate_per_s"], 6.0, delta=0.6)
        self.assertEqual(fitted["noise_max_qty"], 7)
        # The traded price follows a delayed book, so volatility is recovered roughly.
        self.assertAlmostEqual(fitted["fundamental_vol_ticks_per_sqrt_s"], 2.0, delta=0.6)

    def test_csv_and_scenario(self) -> None:
        rows = simulated_trades(SimConfig(duration_s=60, bots=BotMix(noise_rate=5)), seed=1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trades.csv"
            with path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["timestamp_s", "price", "qty", "side"])
                writer.writerows([r.ts_s, r.price, r.qty, r.side] for r in reversed(rows))
            self.assertEqual(read_trades(path), sorted(rows, key=lambda r: (r.ts_s, r.side, r.price, r.qty)))
        scenario = calibrated_scenario(calibrate(rows), duration_s=30)
        self.assertTrue(scenario.held_out)
        self.assertGreater(scenario.sim.bots.noise_rate, 0)


if __name__ == "__main__":
    unittest.main()
