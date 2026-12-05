import unittest

from adversarial_agent.book.market import MarketView
from adversarial_agent.book.own_orders import OwnOrders
from adversarial_agent.core.actions import Cancel, PlaceLimit
from adversarial_agent.core.config import RiskConfig
from adversarial_agent.core.events import BookUpdate
from adversarial_agent.core.types import Side
from adversarial_agent.risk.gate import RiskGate


class RiskGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = RiskGate(RiskConfig(position_limit=10, max_order_qty=10))
        self.orders = OwnOrders()
        self.market = MarketView()
        self.market.on_book(BookUpdate(0, 99, 5, 102, 5))

    def release(self, *actions, position: int = 0, halted: bool = False):
        return self.gate.release(list(actions), self.orders, position, self.market, halted)

    def test_pending_cancel_still_counts_toward_limit(self) -> None:
        self.assertEqual(len(self.release(PlaceLimit(1, Side.BUY, 98, 6))), 1)
        self.assertEqual(len(self.release(Cancel(1))), 1)
        self.assertEqual(self.release(PlaceLimit(2, Side.BUY, 98, 6)), [])
        self.assertEqual(self.gate.rejections["position_limit"], 1)

    def test_limit_includes_position(self) -> None:
        self.assertEqual(self.release(PlaceLimit(1, Side.SELL, 103, 5), position=-6), [])
        self.assertEqual(len(self.release(PlaceLimit(2, Side.SELL, 103, 4), position=-6)), 1)

    def test_batch_sees_its_own_earlier_orders(self) -> None:
        released = self.release(PlaceLimit(1, Side.BUY, 98, 6), PlaceLimit(2, Side.BUY, 97, 6))
        self.assertEqual([a.order_id for a in released], [1])

    def test_never_crosses_own_orders(self) -> None:
        self.release(PlaceLimit(1, Side.SELL, 101, 1))
        self.assertEqual(self.release(PlaceLimit(2, Side.BUY, 101, 1)), [])
        self.assertEqual(self.gate.rejections["self_cross"], 1)

    def test_post_only(self) -> None:
        self.assertEqual(self.release(PlaceLimit(1, Side.BUY, 102, 1)), [])
        self.assertEqual(self.gate.rejections["would_take"], 1)

    def test_halted_blocks_placement_but_not_cancels(self) -> None:
        self.release(PlaceLimit(1, Side.BUY, 98, 1))
        self.assertEqual(self.release(PlaceLimit(2, Side.BUY, 97, 1), halted=True), [])
        self.assertEqual(self.release(Cancel(1), halted=True), [Cancel(1)])

    def test_size_bounds_and_duplicate_ids(self) -> None:
        self.assertEqual(self.release(PlaceLimit(1, Side.BUY, 98, 0)), [])
        self.assertEqual(self.release(PlaceLimit(1, Side.BUY, 98, 11)), [])
        self.release(PlaceLimit(1, Side.BUY, 98, 1))
        self.assertEqual(self.release(PlaceLimit(1, Side.BUY, 97, 1)), [])
        self.assertEqual(self.release(Cancel(1), Cancel(1)), [Cancel(1)])


if __name__ == "__main__":
    unittest.main()
