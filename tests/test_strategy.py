"""The Avellaneda-Stoikov quoter, toxicity scoring and the fill guard."""

import math
import unittest

from adversarial_agent.core.config import StrategyConfig
from adversarial_agent.core.types import Side
from adversarial_agent.strategy.quoter import AvellanedaStoikovQuoter, QuoteInputs
from adversarial_agent.strategy.toxicity import NO_TOXICITY, NO_WIDENING, SideToxicity, SideWidening, danger, fill_guard, side_toxicity


def inputs(**overrides) -> QuoteInputs:
    values = dict(fair=10_000.0, mid=10_000.0, variance_per_s=1.0, position=0, toxicity=NO_TOXICITY,
                  best_bid=9_995, best_ask=10_005, fee_floor_ticks=0)
    values.update(overrides)
    return QuoteInputs(**values)


class StrategyTest(unittest.TestCase):
    def setUp(self) -> None:
        # Explicit values so these properties do not depend on tuned defaults.
        self.cfg = StrategyConfig(risk_aversion=0.05, horizon_s=5.0, fill_intensity_k=0.5,
                                  toxicity_markout_weight=0.6, toxicity_flow_weight=0.4)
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

    def test_fill_guard_steps_back_the_filled_side_and_decays(self) -> None:
        cfg = StrategyConfig(fill_guard_ticks=2.0, fill_guard_halflife_s=0.5)
        last = {Side.BUY: 1_000_000, Side.SELL: None}
        self.assertEqual(fill_guard(last, 1_000_000, cfg), SideWidening(2.0, 0.0))
        self.assertAlmostEqual(fill_guard(last, 1_500_000, cfg).bid, 1.0)
        self.assertEqual(fill_guard(last, 1_000_000, StrategyConfig()), NO_WIDENING)

    def test_guard_widens_only_its_side(self) -> None:
        clean = self.quoter.quote(inputs())
        guarded = self.quoter.quote(inputs(guard=SideWidening(bid=3.0, ask=0.0)))
        self.assertEqual(clean.bid.px - guarded.bid.px, 3)
        self.assertEqual(guarded.ask, clean.ask)

    def test_selling_pressure_marks_bid_toxic(self) -> None:
        tox = side_toxicity({Side.BUY: -2.0, Side.SELL: 0.0}, flow_imbalance=-1.0, cfg=self.cfg)
        self.assertTrue(math.isclose(tox.bid, 1.0))
        self.assertEqual(tox.ask, 0.0)
    def test_danger_steps_back_the_side_the_price_runs_into(self) -> None:
        cfg = StrategyConfig(danger_widen_per_tick=1.0, danger_pull_ticks=3.0)
        widen, pull = danger(2.0, cfg)
        self.assertEqual(widen, SideWidening(bid=0.0, ask=2.0))
        self.assertEqual(pull, NO_TOXICITY)
        widen, pull = danger(-3.0, cfg)
        self.assertEqual(widen.bid, 3.0)
        self.assertEqual(pull, SideToxicity(bid=1.0, ask=0.0))
        self.assertEqual(danger(5.0, StrategyConfig()), (NO_WIDENING, NO_TOXICITY))

    def test_longer_horizon_skews_inventory_harder(self) -> None:
        short = self.quoter.quote(inputs(position=20, horizon_s=0.5))
        long = self.quoter.quote(inputs(position=20, horizon_s=10.0))
        self.assertLess(long.ask.px, short.ask.px)

    def test_size_skew_sells_more_when_long(self) -> None:
        quoter = AvellanedaStoikovQuoter(StrategyConfig(size_skew=1.0, size_skew_scale_lots=50, base_size=6))
        pair = quoter.quote(inputs(position=25))
        self.assertLess(pair.bid.qty, pair.ask.qty)


if __name__ == "__main__":
    unittest.main()
