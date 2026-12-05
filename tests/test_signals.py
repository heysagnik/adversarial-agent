"""Fair price, volatility, markouts and trade-flow imbalance."""

import unittest

from adversarial_agent.core.config import US_PER_S
from adversarial_agent.core.events import BookUpdate, Fill, Trade
from adversarial_agent.core.types import Side
from adversarial_agent.signals.fair import external_top, fair_price
from adversarial_agent.signals.flow import FlowImbalance
from adversarial_agent.signals.markouts import MarkoutTracker
from adversarial_agent.signals.volatility import EwmaVolatility


class SignalTest(unittest.TestCase):
    def test_microprice_leans_toward_thin_side(self) -> None:
        top = BookUpdate(0, 100, 30, 102, 10)
        self.assertEqual(fair_price(top, 0.0), 101)
        self.assertGreater(fair_price(top, 1.0), 101)

    def test_external_top_ignores_side_that_is_only_ours(self) -> None:
        top = BookUpdate(0, 100, 5, 102, 7)
        self.assertIsNone(external_top(top, own_bid_qty=5, own_ask_qty=0))
        self.assertEqual(external_top(top, own_bid_qty=2, own_ask_qty=0).bid_qty, 3)

    def test_volatility_tracks_move_rate(self) -> None:
        vol = EwmaVolatility(halflife_s=1.0, initial_vol_ticks_per_sqrt_s=0.0)
        mid = 100.0
        for step in range(1, 2_001):
            mid += 1 if step % 2 else -1
            vol.update(step * US_PER_S // 10, mid)
        # One squared tick every 0.1 s is 10 ticks^2 per second.
        self.assertAlmostEqual(vol.variance_per_s, 10.0, delta=0.5)

    def test_markout_sign(self) -> None:
        tracker = MarkoutTracker(horizon_us=1_000, halflife_fills=1)
        tracker.on_fill(Fill(0, 1, 1, Side.BUY, 100, 2, 0))
        tracker.on_mid(1_000, 97.0)
        self.assertEqual(tracker.mean_per_lot, -3.0)
        self.assertLess(tracker.ewma[Side.BUY], 0)

    def test_flow_imbalance(self) -> None:
        flow = FlowImbalance(halflife_s=1.0)
        flow.on_trade(Trade(0, 100, 3, Side.SELL))
        flow.on_trade(Trade(0, 100, 1, Side.BUY))
        self.assertEqual(flow.value, -0.5)

if __name__ == "__main__":
    unittest.main()
