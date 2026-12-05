"""Each bot alone: the adversaries, the liquidity provider and the competing market maker."""

import unittest

from adversarial_agent.core.config import BotMix, SimConfig
from adversarial_agent.core.types import Side
from adversarial_agent.sim.bots import AdaptiveSpoofer, CompetingMarketMaker, LiquidityProvider, Sniper
from tests.fakes import FakeVenue, RestingVenue


class AdaptiveBotTest(unittest.TestCase):
    def test_sniper_hits_only_stale_agent_quotes_at_their_price(self) -> None:
        cfg = SimConfig(bots=BotMix(sniper_rate=1.0))
        orders = [(Side.BUY, 10_003, 4), (Side.SELL, 10_010, 4), (Side.BUY, 9_995, 4)]
        venue = FakeVenue(value=10_000.0, mid=10_000.0, best={Side.BUY: 9_995, Side.SELL: 10_005}, agent_orders=orders)
        Sniper(cfg, "agent").wake(0, venue)
        self.assertEqual(venue.iocs, [(Side.SELL, 10_003, 4)])

    def test_spoofer_converges_on_the_profitable_arm(self) -> None:
        cfg = SimConfig(bots=BotMix(adaptive_spoof_rate=1.0), adaptive_spoof_epsilon=0.1)
        bot = AdaptiveSpoofer(cfg)
        # Buys fill at the ask (10_005) and sells at the bid (9_995). With the mid at 10_010
        # only buying pays, which means spoofing the sell side.
        venue = FakeVenue(value=10_000.0, mid=10_010.0, best={Side.BUY: 9_995, Side.SELL: 10_005})
        now = 0
        for _ in range(400):
            now = bot.wake(now, venue)
        best_arm = max(range(len(bot.arms)), key=lambda i: bot.pulls[i])
        self.assertIs(bot.arms[best_arm][0], Side.SELL)
        sell_pulls = sum(n for (side, _), n in zip(bot.arms, bot.pulls) if side is Side.SELL)
        self.assertGreater(sell_pulls, 0.8 * sum(bot.pulls))


class QuotingBotTest(unittest.TestCase):
    def test_liquidity_provider_keeps_unchanged_levels_and_their_queue_place(self) -> None:
        cfg = SimConfig()
        venue = RestingVenue(10_000.0)
        lp = LiquidityProvider(cfg)
        lp.wake(0, venue)
        first_ids = set(venue.resting)
        self.assertEqual(len(first_ids), 2 * cfg.lp_levels)
        lp.wake(cfg.lp_refresh_us, venue)
        self.assertEqual(set(venue.resting), first_ids)
        self.assertEqual(venue.cancels, 0)
        venue.value = 10_002.0
        lp.wake(2 * cfg.lp_refresh_us, venue)
        self.assertGreater(venue.cancels, 0)
        self.assertTrue(first_ids & set(venue.resting), "levels still wanted should survive a move")

    def test_competitor_quotes_tight_skews_and_respects_its_cap(self) -> None:
        cfg = SimConfig()
        flat = RestingVenue(10_000.0)
        CompetingMarketMaker(cfg).wake(0, flat)
        prices = sorted(px for _, px, _ in flat.resting.values())
        self.assertEqual(prices, [10_000 - cfg.competitor_half_spread_ticks, 10_000 + cfg.competitor_half_spread_ticks])
        capped = RestingVenue(10_000.0, position=cfg.competitor_max_position)
        CompetingMarketMaker(cfg).wake(0, capped)
        self.assertEqual([side for side, _, _ in capped.resting.values()], [Side.SELL])

if __name__ == "__main__":
    unittest.main()
