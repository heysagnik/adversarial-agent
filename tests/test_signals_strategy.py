import math
import unittest

from mm.core.config import US_PER_S, StrategyConfig
from mm.core.events import BookUpdate, Fill, Trade
from mm.core.types import Side
from mm.signals.fair import external_top, fair_price
from mm.signals.flow import FlowImbalance
from mm.signals.markouts import MarkoutTracker
from mm.signals.volatility import EwmaVolatility
from mm.strategy.quoter import AvellanedaStoikovQuoter, QuoteInputs
from mm.strategy.toxicity import NO_TOXICITY, SideToxicity, side_toxicity


def inputs(**overrides) -> QuoteInputs:
    values = dict(fair=10_000.0, mid=10_000.0, variance_per_s=1.0, position=0, toxicity=NO_TOXICITY,
                  best_bid=9_995, best_ask=10_005, fee_floor_ticks=0)
    values.update(overrides)
    return QuoteInputs(**values)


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


class StrategyTest(unittest.TestCase):
    def setUp(self) -> None:
        # Explicit values so these properties do not depend on tuned defaults.
        self.cfg = StrategyConfig(risk_aversion=0.05, horizon_s=5.0, fill_intensity_k=0.5)
        self.quoter = AvellanedaStoikovQuoter(self.cfg)

    def test_symmetric_when_flat(self) -> None:
        pair = self.quoter.quote(inputs())
        self.assertEqual(10_000 - pair.bid.px, pair.ask.px - 10_000)

    def test_long_inventory_skews_quotes_down(self) -> None:
        flat = self.quoter.quote(inputs())
        long = self.quoter.quote(inputs(position=40))
        self.assertLess(long.bid.px, flat.bid.px)
        self.assertLess(long.ask.px, flat.ask.px)

    def test_spread_never_below_floor(self) -> None:
        pair = self.quoter.quote(inputs(variance_per_s=0.0, fee_floor_ticks=3))
        self.assertGreaterEqual(10_000 - pair.bid.px, self.cfg.min_half_spread_ticks + 3)

    def test_quotes_stay_passive(self) -> None:
        pair = self.quoter.quote(inputs(fair=10_020.0, best_ask=10_001))
        self.assertLess(pair.bid.px, 10_001)

    def test_toxic_side_widens_shrinks_then_pulls(self) -> None:
        mild = self.quoter.quote(inputs(toxicity=SideToxicity(bid=0.5, ask=0.0)))
        clean = self.quoter.quote(inputs())
        self.assertLess(mild.bid.px, clean.bid.px)
        self.assertLess(mild.bid.qty, clean.bid.qty)
        self.assertEqual(mild.ask, clean.ask)
        pulled = self.quoter.quote(inputs(toxicity=SideToxicity(bid=1.0, ask=0.0)))
        self.assertIsNone(pulled.bid)

    def test_selling_pressure_marks_bid_toxic(self) -> None:
        tox = side_toxicity({Side.BUY: -2.0, Side.SELL: 0.0}, flow_imbalance=-1.0, cfg=self.cfg)
        self.assertTrue(math.isclose(tox.bid, 1.0))
        self.assertEqual(tox.ask, 0.0)


if __name__ == "__main__":
    unittest.main()
