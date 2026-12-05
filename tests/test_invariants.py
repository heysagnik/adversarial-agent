"""Property tests: random event sequences, including hostile ones, never break the invariants."""

import random
import unittest

from adversarial_agent.book.ledger import Ledger
from adversarial_agent.core.actions import PlaceLimit
from adversarial_agent.core.config import BotMix, SimConfig
from adversarial_agent.core.events import Ack, BookUpdate, Fill, Reject, Timer, Trade
from adversarial_agent.core.types import RequestKind, Side
from tests.helpers import MIXED, ManualClock, make_agent, run_sim, tight_config

LIMIT = 10
STEPS = 3_000
FUZZ_SEEDS = range(20)


def random_event(rng: random.Random, now: int, agent, fill_ids: list[int]):
    """Fills reference real and fake orders with any size, and replay old fill ids."""
    orders = agent.orders.all()
    kind = rng.random()
    if kind < 0.35:
        bid = rng.randint(9_990, 10_010)
        return BookUpdate(now, bid, rng.randint(1, 30), bid + rng.randint(1, 4), rng.randint(1, 30))
    if kind < 0.45:
        return Trade(now, rng.randint(9_990, 10_010), rng.randint(1, 5), rng.choice(list(Side)))
    if kind < 0.70:
        if fill_ids and rng.random() < 0.2:
            fill_id = rng.choice(fill_ids)
        else:
            fill_id = len(fill_ids) + 1
            fill_ids.append(fill_id)
        target = rng.choice(orders) if orders and rng.random() < 0.9 else None
        order_id = target.order_id if target else rng.randint(1, 10_000)
        side = target.side if target and rng.random() < 0.95 else rng.choice(list(Side))
        px = target.px if target else 10_000
        qty = rng.randint(1, target.remaining + 2) if target else rng.randint(1, 5)
        return Fill(now, fill_id, order_id, side, px, qty, 0)
    if kind < 0.90 and orders:
        order = rng.choice(orders)
        request = rng.choice(list(RequestKind))
        if rng.random() < 0.8:
            return Ack(now, order.order_id, request)
        return Reject(now, order.order_id, request, "fuzz")
    return Timer(now)


class RandomSequenceTest(unittest.TestCase):
    def test_invariants_hold_for_random_event_sequences(self) -> None:
        for seed in FUZZ_SEEDS:
            with self.subTest(seed=seed):
                self._run(seed)

    def _run(self, seed: int) -> None:
        rng = random.Random(seed)
        clock = ManualClock()
        agent = make_agent(tight_config(LIMIT), clock)
        fill_ids: list[int] = []
        placed = 0
        for _ in range(STEPS):
            clock.now += rng.randint(0, 50_000)
            if agent.monitor.kill_reason is not None:
                # Unknown-order fills latch the kill switch; restart to keep exercising quoting.
                agent = make_agent(tight_config(LIMIT), clock)
            actions = agent.on_event(random_event(rng, clock.now, agent, fill_ids))
            placed += sum(isinstance(a, PlaceLimit) for a in actions)
            position = agent.ledger.position
            self.assertLessEqual(agent.orders.worst_case_long(position), LIMIT)
            self.assertGreaterEqual(agent.orders.worst_case_short(position), -LIMIT)
            bids = [o.px for o in agent.orders.on_side(Side.BUY)]
            asks = [o.px for o in agent.orders.on_side(Side.SELL)]
            if bids and asks:
                self.assertLess(max(bids), min(asks))
            self.assertEqual(Ledger.rebuild(agent.ledger.fills), agent.ledger.balances())
            fill_ids_applied = [f.fill_id for f in agent.ledger.fills]
            self.assertEqual(len(fill_ids_applied), len(set(fill_ids_applied)))
        self.assertGreater(placed, 0, "fuzz never exercised order placement")


class SimulatedMarketTest(unittest.TestCase):
    """The exchange's own records, not the agent's beliefs, stay within limits."""

    def test_no_violations_under_adversarial_flow_with_tight_limit(self) -> None:
        heavy = BotMix(noise_rate=20, informed_rate=10, momentum_rate=5, spoof_rate=3)
        sim = SimConfig(duration_s=20, bots=heavy)
        for seed in range(4):
            with self.subTest(seed=seed):
                result, agent = run_sim(sim, tight_config(LIMIT), seed)
                self.assertEqual(result.invariant_violations, ())
                self.assertGreater(len(result.agent_executions), 0)
                self.assertLessEqual(max(abs(q) for q in result.inventory), LIMIT)

    def test_ledger_reconciles_with_exchange_and_fill_log(self) -> None:
        for seed in range(3):
            with self.subTest(seed=seed):
                result, agent = run_sim(SimConfig(duration_s=20, bots=MIXED), tight_config(), seed)
                rebuilt = Ledger.rebuild(agent.ledger.fills)
                self.assertEqual(rebuilt, agent.ledger.balances())
                self.assertEqual(rebuilt.cash, result.cash)
                self.assertEqual(rebuilt.position, result.position)
                self.assertEqual(
                    sorted(f.fill_id for f in agent.ledger.fills),
                    sorted(e.fill_id for e in result.agent_executions),
                )

    def test_high_latency_does_not_break_limits(self) -> None:
        sim = SimConfig(duration_s=20, bots=MIXED, latency_min_us=20_000, latency_max_us=80_000)
        result, _ = run_sim(sim, tight_config(LIMIT), seed=11)
        self.assertEqual(result.invariant_violations, ())


if __name__ == "__main__":
    unittest.main()
