"""No fill is applied twice or beyond its order's quantity."""

import unittest

from adversarial_agent.book.own_orders import FillOutcome
from adversarial_agent.core.actions import PlaceLimit
from adversarial_agent.core.events import Fill
from adversarial_agent.core.types import Side
from tests.helpers import ManualClock, make_agent, tight_config


class FillSafetyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = make_agent(tight_config(), ManualClock())
        self.agent.orders.add_pending(PlaceLimit(1, Side.BUY, 100, 5))

    def fill(self, fill_id: int, qty: int, side: Side = Side.BUY, order_id: int = 1) -> Fill:
        return Fill(0, fill_id, order_id, side, 100, qty, 0)

    def test_duplicate_fill_is_applied_once(self) -> None:
        self.agent.on_event(self.fill(7, 2))
        self.agent.on_event(self.fill(7, 2))
        self.assertEqual(self.agent.ledger.position, 2)
        self.assertEqual(self.agent.fill_outcomes[FillOutcome.DUPLICATE], 1)
        self.assertIsNone(self.agent.monitor.kill_reason)

    def test_replayed_fill_after_order_completed_is_ignored(self) -> None:
        self.agent.on_event(self.fill(1, 5))
        self.agent.on_event(self.fill(1, 5))
        self.assertEqual(self.agent.ledger.position, 5)
        self.assertEqual(len(self.agent.ledger.fills), 1)

    def test_overfill_is_rejected_and_kills(self) -> None:
        self.agent.on_event(self.fill(1, 3))
        self.agent.on_event(self.fill(2, 3))
        self.assertEqual(self.agent.ledger.position, 3)
        self.assertEqual(self.agent.monitor.kill_reason, "fill_overfill")

    def test_fill_for_unknown_order_kills(self) -> None:
        self.agent.on_event(self.fill(1, 1, order_id=99))
        self.assertEqual(self.agent.ledger.position, 0)
        self.assertEqual(self.agent.monitor.kill_reason, "fill_unknown_order")

    def test_fill_on_wrong_side_kills(self) -> None:
        self.agent.on_event(self.fill(1, 1, side=Side.SELL))
        self.assertEqual(self.agent.ledger.position, 0)
        self.assertEqual(self.agent.monitor.kill_reason, "fill_mismatch")


if __name__ == "__main__":
    unittest.main()
