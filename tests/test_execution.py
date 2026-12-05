"""The order manager keeps queue place without ever resting more aggressively than wanted,
and the placement policy only ever makes quotes less aggressive."""

import unittest

from adversarial_agent.book.own_orders import OwnOrders
from adversarial_agent.core.actions import Cancel, PlaceLimit
from adversarial_agent.core.config import RiskConfig, StrategyConfig
from adversarial_agent.core.types import Side
from adversarial_agent.execution.order_manager import OrderManager
from adversarial_agent.strategy.placement import place
from adversarial_agent.strategy.quoter import Quote, QuotePair


def manager_with_bid(px: int, tolerance: int) -> OrderManager:
    orders = OwnOrders()
    orders.add_pending(PlaceLimit(999, Side.BUY, px, 5))
    orders.on_place_ack(999)
    return OrderManager(orders, RiskConfig(position_limit=100), tolerance)


class OrderManagerTest(unittest.TestCase):
    def test_keeps_a_slightly_less_aggressive_order_for_its_queue_place(self) -> None:
        manager = manager_with_bid(98, tolerance=2)
        self.assertEqual(manager.reconcile(QuotePair(Quote(100, 5), None), position=0), [])

    def test_replaces_an_order_beyond_the_tolerance(self) -> None:
        manager = manager_with_bid(97, tolerance=2)
        actions = manager.reconcile(QuotePair(Quote(100, 5), None), position=0)
        self.assertIn(Cancel(999), actions)
        self.assertTrue(any(isinstance(a, PlaceLimit) and a.px == 100 for a in actions))

    def test_always_replaces_an_order_more_aggressive_than_wanted(self) -> None:
        manager = manager_with_bid(101, tolerance=5)
        actions = manager.reconcile(QuotePair(Quote(100, 5), None), position=0)
        self.assertIn(Cancel(999), actions)

    def test_zero_tolerance_requires_the_exact_price(self) -> None:
        manager = manager_with_bid(99, tolerance=0)
        self.assertIn(Cancel(999), manager.reconcile(QuotePair(Quote(100, 5), None), position=0))


class PlacementTest(unittest.TestCase):
    def test_joins_instead_of_improving_on_thin_edge(self) -> None:
        cfg = StrategyConfig(improve_min_edge_ticks=2.0)
        wanted = QuotePair(Quote(100, 5), Quote(102, 5))
        placed = place(wanted, fair=101.0, ext_bid=99, ext_ask=103, cfg=cfg)
        self.assertEqual(placed, QuotePair(Quote(99, 5), Quote(103, 5)))

    def test_improves_when_edge_pays_and_never_adds_aggression(self) -> None:
        cfg = StrategyConfig(improve_min_edge_ticks=2.0)
        wanted = QuotePair(Quote(100, 5), Quote(106, 5))
        placed = place(wanted, fair=103.0, ext_bid=99, ext_ask=107, cfg=cfg)
        self.assertEqual(placed, wanted)
        self.assertEqual(place(wanted, 103.0, 99, 107, StrategyConfig()), wanted)


if __name__ == "__main__":
    unittest.main()
