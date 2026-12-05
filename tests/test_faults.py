"""Fault injection: stale data and drawdown breaches stop quoting and cancel orders."""

import unittest
from dataclasses import replace

from adversarial_agent.core.actions import PlaceLimit
from adversarial_agent.core.config import US_PER_S, AgentConfig, BotMix, RiskConfig, SimConfig
from tests.helpers import MIXED, LogEntry, run_sim

OUTAGE_START_S = 5.0
OUTAGE_END_S = 9.0


def places(entry: LogEntry) -> bool:
    return any(isinstance(a, PlaceLimit) for a in entry.actions)


class StaleDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sim = SimConfig(duration_s=12, bots=MIXED, outage_start_s=OUTAGE_START_S, outage_end_s=OUTAGE_END_S)
        config = AgentConfig()
        cls.result, recorder = run_sim(sim, config, seed=3, record=True)
        cls.log = recorder.log
        # The last update before the outage is stamped no later than its start, and the
        # timer fires every interval, so the halt must have happened by this time.
        cls.halt_by = int(OUTAGE_START_S * US_PER_S) + config.risk.stale_after_us + sim.timer_interval_us
        cls.end = int(OUTAGE_END_S * US_PER_S)
        cls.during = [e for e in cls.log if cls.halt_by <= e.ts < cls.end]

    def test_quoted_before_outage(self) -> None:
        self.assertTrue(any(places(e) for e in self.log if e.ts < OUTAGE_START_S * US_PER_S))

    def test_halted_with_every_order_cancelled_while_stale(self) -> None:
        self.assertTrue(self.during)
        for entry in self.during:
            self.assertTrue(entry.halted)
            self.assertFalse(places(entry))
            self.assertEqual(entry.uncancelled_orders, 0)

    def test_quoting_resumes_after_feed_returns(self) -> None:
        self.assertTrue(any(places(e) for e in self.log if e.ts >= self.end))
        self.assertEqual(self.result.invariant_violations, ())


class DrawdownKillTest(unittest.TestCase):
    def test_drawdown_breach_latches_kill_switch_and_cancels(self) -> None:
        # A one tick-lot limit makes the breach certain whatever the strategy earns.
        config = replace(AgentConfig(), risk=RiskConfig(max_drawdown=1))
        sim = SimConfig(
            duration_s=20,
            bots=BotMix(noise_rate=2, informed_rate=6, spoof_rate=2),
            fundamental_vol_ticks_per_sqrt_s=3.0,
        )
        result, recorder = run_sim(sim, config, seed=1, record=True)
        kill_index = next(i for i, e in enumerate(recorder.log) if e.kill_reason is not None)
        after = recorder.log[kill_index:]
        self.assertEqual(after[0].kill_reason, "drawdown")
        self.assertTrue(any(places(e) for e in recorder.log[:kill_index]))
        for entry in after:
            self.assertTrue(entry.halted)
            self.assertFalse(places(entry))
            self.assertEqual(entry.uncancelled_orders, 0)
        self.assertEqual(result.invariant_violations, ())



class CircuitBreakerTest(unittest.TestCase):
    def test_fast_loss_pauses_then_resumes_without_latching(self) -> None:
        from adversarial_agent.core.config import RiskConfig
        from adversarial_agent.risk.monitor import RiskMonitor

        monitor = RiskMonitor(RiskConfig(pause_loss=100, pause_window_us=1_000, pause_cooldown_us=5_000))
        monitor.update_staleness(False)
        monitor.update_equity(1_000, now=0)
        monitor.update_equity(950, now=500)
        self.assertFalse(monitor.halted, "a loss within the threshold does not pause")
        monitor.update_equity(850, now=900)
        self.assertTrue(monitor.paused)
        self.assertIsNone(monitor.kill_reason)
        monitor.update_equity(850, now=5_899)
        self.assertTrue(monitor.halted)
        monitor.update_equity(850, now=5_900)
        self.assertFalse(monitor.halted, "quoting resumes after the cooldown")

    def test_old_peaks_leave_the_window(self) -> None:
        from adversarial_agent.core.config import RiskConfig
        from adversarial_agent.risk.monitor import RiskMonitor

        monitor = RiskMonitor(RiskConfig(pause_loss=100, pause_window_us=1_000, pause_cooldown_us=5_000))
        monitor.update_equity(1_000, now=0)
        monitor.update_equity(850, now=2_000)
        self.assertFalse(monitor.paused, "a slow decline over more than the window is not a fast loss")

if __name__ == "__main__":
    unittest.main()
