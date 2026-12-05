import unittest

from adversarial_agent.core.config import FeeConfig
from adversarial_agent.core.types import Side
from adversarial_agent.sim.exchange import Exchange


class ExchangeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.ex = Exchange(FeeConfig(maker_bps=0, taker_bps=2))

    def test_price_then_time_priority(self) -> None:
        self.ex.submit_limit("a", 1, Side.SELL, 101, 5, post_only=True)
        self.ex.submit_limit("b", 1, Side.SELL, 100, 5, post_only=True)
        self.ex.submit_limit("c", 1, Side.SELL, 100, 5, post_only=True)
        result = self.ex.submit_market("t", 1, Side.BUY, 12)
        makers = [(e.owner, e.px, e.qty) for e in result.executions if e.owner != "t"]
        self.assertEqual(makers, [("b", 100, 5), ("c", 100, 5), ("a", 101, 2)])
        self.assertEqual(self.ex.best(Side.SELL), (101, 3))

    def test_post_only_rejects_crossing_order(self) -> None:
        self.ex.submit_limit("a", 1, Side.SELL, 100, 5, post_only=True)
        result = self.ex.submit_limit("b", 1, Side.BUY, 100, 1, post_only=True)
        self.assertFalse(result.accepted)
        self.assertEqual(result.reason, "would_take")

    def test_cancel_removes_order_and_empty_level(self) -> None:
        self.ex.submit_limit("a", 1, Side.BUY, 99, 5, post_only=True)
        self.assertTrue(self.ex.cancel("a", 1))
        self.assertFalse(self.ex.cancel("a", 1))
        self.assertEqual(self.ex.best(Side.BUY), (None, 0))

    def test_fees_and_cash_are_conserved_apart_from_fees(self) -> None:
        self.ex.submit_limit("m", 1, Side.SELL, 10_000, 3, post_only=True)
        self.ex.submit_market("t", 1, Side.BUY, 3)
        taker_fee = -(-10_000 * 3 * 2 // 10_000)
        self.assertEqual(self.ex.cash["m"], 30_000)
        self.assertEqual(self.ex.cash["t"], -30_000 - taker_fee)
        self.assertEqual(self.ex.positions["m"] + self.ex.positions["t"], 0)

    def test_liquidation_walks_book_and_penalises_missing_depth(self) -> None:
        self.ex.submit_limit("m", 1, Side.BUY, 100, 2, post_only=True)
        self.ex.submit_limit("m", 2, Side.BUY, 99, 2, post_only=True)
        notional = 100 * 2 + 99 * 2 + (99 - 10) * 1
        fee = -(-notional * 2 // 10_000)
        self.assertEqual(self.ex.liquidation_cash(5, penalty_ticks=10), notional - fee)
        self.assertEqual(self.ex.best(Side.BUY), (100, 2))


    def test_depth_lists_best_levels_first(self) -> None:
        ex = self.ex
        for oid, (side, px, qty) in enumerate([(Side.BUY, 99, 5), (Side.BUY, 98, 7), (Side.BUY, 99, 2), (Side.SELL, 101, 4), (Side.SELL, 103, 1)], 1):
            ex.submit_limit("bot", oid, side, px, qty, post_only=True)
        self.assertEqual(ex.depth(Side.BUY, 5), ((99, 7), (98, 7)))
        self.assertEqual(ex.depth(Side.SELL, 1), ((101, 4),))

if __name__ == "__main__":
    unittest.main()
