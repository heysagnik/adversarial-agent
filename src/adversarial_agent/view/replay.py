"""Records one simulation and writes a self-contained HTML page that replays it.

    PYTHONPATH=src python -m adversarial_agent.view.replay --scenario adaptive_adversaries --out out/replay.html
"""

import argparse
import json
import sys
from pathlib import Path

from adversarial_agent.core.config import US_PER_S, AgentConfig
from adversarial_agent.eval.experiment import find, simulate, strategies
from adversarial_agent.eval.scenarios import Scenario, scenarios
from adversarial_agent.sim.simulator import SimResult, Snapshot

TICKS_PER_UNIT = 100
TEMPLATE = Path(__file__).with_name("replay_template.html")
PLACEHOLDER = "__TRACE__"


def _price(ticks: float | None) -> float | None:
    return None if ticks is None else round(ticks / TICKS_PER_UNIT, 4)


def build_trace(snapshots: list[Snapshot], result: SimResult, scenario: Scenario,
                strategy: str, seed: int, limit: int, kill_reason: str | None) -> dict[str, object]:
    """Column-oriented so the page can index every series by sample number."""
    regime_names: list[str] = []
    for snap in snapshots:
        if snap.regime not in regime_names:
            regime_names.append(snap.regime)
    return {
        "meta": {
            "scenario": scenario.name,
            "strategy": strategy,
            "seed": seed,
            "duration_s": scenario.sim.duration_s,
            "limit": limit,
            "final_pnl": result.final_pnl / TICKS_PER_UNIT,
            "violations": len(result.invariant_violations),
            "kill_reason": kill_reason,
        },
        "t": [s.ts / US_PER_S for s in snapshots],
        "regime": [regime_names.index(s.regime) for s in snapshots],
        "regime_names": regime_names,
        "value": [_price(s.fundamental) for s in snapshots],
        "bid": [_price(s.bid_px) for s in snapshots],
        "ask": [_price(s.ask_px) for s in snapshots],
        "agent_bid": [_price(s.agent_bid_px) for s in snapshots],
        "agent_ask": [_price(s.agent_ask_px) for s in snapshots],
        "position": [s.position for s in snapshots],
        "pnl": [s.equity / TICKS_PER_UNIT for s in snapshots],
        "fills": [
            [snap.ts / US_PER_S, f.side.sign, _price(f.px), f.qty] for snap in snapshots for f in snap.new_fills
        ],
    }


def render_html(trace: dict[str, object]) -> str:
    # Escaping "</" keeps a stray "</script>" inside the data from closing the tag.
    payload = json.dumps(trace, separators=(",", ":")).replace("</", "<\\/")
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"template must contain {PLACEHOLDER} exactly once")
    return template.replace(PLACEHOLDER, payload)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent.view.replay", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--scenario", default="regime_switching")
    parser.add_argument("--strategy", default="as_toxicity_filter")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duration", type=float, default=60.0)
    parser.add_argument("--out", type=Path, default=Path("out/replay.html"))
    args = parser.parse_args(argv)

    config = AgentConfig()
    scenario = find(scenarios(args.duration), args.scenario, "scenario")
    strategy = find(strategies(config), args.strategy, "strategy")
    snapshots: list[Snapshot] = []
    result, agent = simulate(scenario, strategy, args.seed, on_snapshot=snapshots.append)
    trace = build_trace(snapshots, result, scenario, strategy.name, args.seed,
                        config.risk.position_limit, agent.monitor.kill_reason)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_html(trace), encoding="utf-8")
    print(f"wrote {args.out} ({len(snapshots)} samples, {len(trace['fills'])} fills)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
