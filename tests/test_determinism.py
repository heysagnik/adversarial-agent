"""Same seed and input give identical output."""

import unittest

from adversarial_agent.core.config import AgentConfig, SimConfig
from tests.helpers import MIXED, run_sim


class DeterminismTest(unittest.TestCase):
    def test_same_seed_is_identical(self) -> None:
        sim = SimConfig(duration_s=15, bots=MIXED)
        first, _ = run_sim(sim, AgentConfig(), seed=42)
        second, _ = run_sim(sim, AgentConfig(), seed=42)
        self.assertGreater(len(first.agent_executions), 0)
        self.assertEqual(first, second)

    def test_different_seed_differs(self) -> None:
        sim = SimConfig(duration_s=15, bots=MIXED)
        first, _ = run_sim(sim, AgentConfig(), seed=1)
        second, _ = run_sim(sim, AgentConfig(), seed=2)
        self.assertNotEqual(first.agent_executions, second.agent_executions)


if __name__ == "__main__":
    unittest.main()
