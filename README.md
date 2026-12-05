# adversarial-agent

A market-making agent that quotes one instrument in a simulated limit order book, stays
within hard risk limits, and defends against adverse selection and toxic flow.
Yubi Engineering Campus Challenge, Problem 3. Python 3.12, standard library only.

## Run

```sh
make run
```

Builds the pinned Docker image, runs the tests, then the evaluation (11 scenarios × 3
strategies × 32 seeds × 30 s, in parallel processes). Writes `out/report.md` and
`out/runs.json`; exits non-zero if a test fails or any run breaks an invariant. A no-cache
build and full run from a fresh clone takes 57 s.

Without `make`:

```sh
docker build -t adversarial-agent:local .
docker run --rm -v "$PWD/out:/app/out" adversarial-agent:local
```

Without Docker:

```sh
PYTHONPATH=src python -m unittest discover -s tests -t .
PYTHONPATH=src python -m adversarial_agent --out out
```

## Watch a run

```sh
PYTHONPATH=src python -m adversarial_agent.view.watch  --scenario adaptive_adversaries
PYTHONPATH=src python -m adversarial_agent.view.replay --scenario adaptive_adversaries --out out/replay.html
```

`watch` streams the run in the terminal; `replay` writes an offline HTML page with
playback, scrubbing and hover values. Both take `--scenario`, `--strategy` and `--seed`.

## How it works

Every event runs the same five stages (`agent.py`):

| Stage | Component | Does |
|---|---|---|
| 1. State | `book/` | Own orders, ledger, latest book |
| 2. Signals | `signals/engine.py` | Fair price, volatility, toxicity, drift, fill rate as one snapshot |
| 3. Safety | `risk/monitor.py` | Stale data or drawdown: halt and cancel everything |
| 4. Decision | `strategy/quoter.py`, `strategy/placement.py` | Wanted bid and ask from signals and inventory; where to stand in the queue |
| 5. Execution | `execution/order_manager.py`, `risk/gate.py` | Diff wanted against resting orders, keeping queue place; release only safe actions |

- **Quoter:** Avellaneda-Stoikov. Quotes centre on a reservation price that leans against
  inventory; the spread widens with realised volatility and never drops below fees.
- **Fair price:** microprice from other participants' liquidity only, so the agent never
  prices off its own quote. Optionally weighted over several book levels.
- **Toxicity filter:** per-side markouts (how the price moved after our fills) widen and
  shrink a side that is being picked off.
- **Queue-keeping execution:** a resting order up to 2 ticks *less* aggressive than wanted
  is kept, so it holds its place in the queue; one more aggressive than wanted is always
  replaced. This cut order churn by two thirds and is the largest single gain (see Tuning).
- **Risk gate:** the only way out. It checks worst-case exposure including orders whose
  cancel is in flight, self-crossing, post-only, size bounds and duplicate ids.
- **Kill switch:** a drawdown breach or an impossible fill halts the agent and cancels
  everything; stale data halts it until fresh data returns.

## The market

A price-time-priority matching engine with 1–10 ms FIFO latency, run against:

| Participant | Behaviour |
|---|---|
| Liquidity provider | Ladders quotes around a delayed true value; keeps its queue place |
| Competing market maker | Quotes 1 tick either side, skews against its inventory |
| Noise traders | Trade at random |
| Informed traders | Trade on the current true value |
| Momentum and spoofer | Chase trends; post fake size to move the price |
| Sniper | Hits stale quotes: omniscient worst case, or public book with a noisy, delayed value |
| Adaptive spoofer | Learns which fake order fools the agent most (bandit) |

The true value moves through calm, normal, volatile and toxic regimes with news jumps,
and every aggressive trade moves it (permanent impact). Seven tuning scenarios and four
held-out ones combine these; `heldout_realistic_adversaries` relaxes the worst cases with a
public-book sniper and 5 ms bot latency.

## Calibrating to real trades

```sh
PYTHONPATH=src python -m adversarial_agent.eval.calibrate trades.csv --out fit.json
PYTHONPATH=src python -m adversarial_agent --calibration fit.json
```

Fits tick size, volatility (bounce-free mid estimate), order rate and order size from a
`timestamp_s,price,qty,side` CSV, and adds a `heldout_calibrated` scenario. A round-trip
test recovers simulated parameters: volatility within about 12%, rate within 2%. Who is
informed, quote lags and depth cannot be read from trades and stay at defaults.

## Invariants

| Invariant | Test |
|---|---|
| Worst-case position within limit, pending cancels included | `test_invariants.py`, `test_risk_gate.py` |
| No fill applied twice or beyond order size | `test_fills.py`, `test_invariants.py` |
| Never crosses its own orders | `test_risk_gate.py`, `test_invariants.py` |
| Ledger matches a rebuild from the fill log and the exchange | `test_invariants.py` |
| Stale data or drawdown stops quoting and cancels | `test_faults.py` |
| Same seed, same output | `test_determinism.py` |

Each test was checked by breaking the code it protects and confirming it fails. Across the
full evaluation there are zero invariant violations.

## Results

Mean PnL in price units over 32 seeds (± 95% Student-t interval); `out/report.md` has every metric.

| Scenario | Fixed spread | Agent, no filter | Agent, filter |
|---|---|---|---|
| noise | 0.6 ± 0.3 | 1.3 ± 0.2 | 1.3 ± 0.2 |
| mixed | 0.4 ± 0.4 | 1.6 ± 0.2 | 1.6 ± 0.2 |
| adaptive_adversaries | 0.1 ± 1.0 | 0.1 ± 0.5 | 0.3 ± 0.4 |
| heldout_high_vol | −0.8 ± 1.0 | 0.4 ± 0.3 | 0.3 ± 0.3 |
| heldout_news_shocks | −5.1 ± 4.0 | −3.4 ± 1.4 | −2.6 ± 1.1 |
| heldout_slow_feed | 0.4 ± 0.3 | 1.7 ± 0.2 | 1.7 ± 0.2 |
| heldout_realistic_adversaries | −1.5 ± 1.8 | −0.3 ± 0.5 | −0.1 ± 0.5 |

Filter versus no filter, paired by seed: **better on held-out news shocks** (PnL +0.77 ± 0.64,
drawdown −1.02 ± 0.56); no shown difference elsewhere, and never worse.
The fixed spread holds two to six times the agent's inventory and, in the held-out scenarios,
up to 2.5× its drawdown. Decision latency in Docker: p50 18 µs, p99 45 µs.

## Tuning

`python -m adversarial_agent.eval.tune --grid quoting|toxicity` grid-searches on tuning
scenarios with seeds 1000+ only; the report uses seeds 0–31, and held-out scenarios are
never tuned on. The objective is PnL minus half the max drawdown. Findings:

- The trade-flow signal lowered PnL in every tuning scenario, so toxicity uses markouts only.
- A post-fill guard lowered PnL at every size; it stays in the code, off by default.
- `--grid placement`: keeping queue place (requote tolerance) raised the objective from 51 to
  76, peaking at 2 ticks (61, 76, 65, 56 for 1–4). On the report seeds it took
  `adaptive_adversaries` from −0.7 to +0.3 and the held-out realistic adversaries from
  −1.1 to −0.1, and lowered drawdown in every scenario. Joining the queue instead of
  improving the best price lost at every threshold: thin-edge fills still beat no fills.
- Leaning the fair price on trade flow and inventory-aware size both lost; off by default.
- `--grid shocks` tried two jump defences. A fast (1 s) volatility estimate helped
  `adaptive_adversaries` (+0.21) but cost more in `regime_switching` (−0.55) and calm
  markets. A loss circuit breaker (pause after a fast loss) never helped: by the time the
  loss shows, the damage is done, and the pause misses the recovery. Both are off.
- `--grid agent` tried book depth, a fast drift (danger) signal and an adaptive horizon.
  All lowered the objective, so all are off by default:
  - **Depth:** much worse. Deeper levels here are the liquidity provider's ladder around a
    300 ms stale price, so they add old information.
  - **Danger signal:** fewer drawdowns, but loses noise flow to the competitor. The book
    moves only after a sniper strikes, so the pull comes too late.
  - **Adaptive horizon:** best in `adaptive_adversaries`, worse in `informed` and `momentum`.

## Limitations

**Performance**

- Profits are small and not positive everywhere. The agent loses in the held-out news
  shocks (−2.6 ± 1.1) and roughly breaks even against the realistic adversaries.
- The toxicity filter is proven better than no filter only in the news shocks; elsewhere
  there is no shown difference.
- Toxic fills look normal when they happen. Neither markouts nor the drift signal catches
  them in time, so the filter widens quotes but never pulls a side. The sniper still takes
  about a fifth of adversarial volume at about −2.5 ticks per lot. Jump defences (fast
  volatility, a circuit breaker) cost more in normal markets than they save in shocks.

**Model**

- By default the agent prices from the top of the book with a constant horizon. Depth and
  an adaptive horizon are implemented but lost on tuning data, so they are off.
- One instrument, one agent. There is no cross-asset hedging or portfolio risk.
- Parameters, including the 2-tick requote tolerance, are tuned to this simulator's tick
  size and spreads; a different market would need retuning.

**Simulation**

- Calibration fits volatility, order flow and size; informed share, quote lag and depth
  stay at plausible defaults.
- The tuning scenarios keep the omniscient sniper and zero bot latency as worst cases; only
  one held-out scenario relaxes them.
- Decision latency is CPython wall-clock time; the report adds reference-loop units to
  compare machines, but a busy laptop can still vary by 2×.
