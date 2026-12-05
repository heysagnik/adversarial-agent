# adversarial-agent

A market-making agent that quotes one instrument in a simulated limit order book, stays
within hard risk limits, and defends against adverse selection and toxic flow.
Yubi Engineering Campus Challenge, Problem 3. Python 3.12, standard library only.

## Run

```sh
make run
```

Builds the pinned Docker image, runs the tests, then the evaluation (10 scenarios × 3
strategies × 8 seeds × 30 s). Writes `out/report.md` and `out/runs.json`; exits non-zero
if a test fails or any run breaks an invariant. A fresh clone takes 34 s with a no-cache
build.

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

Each event goes through one pipeline: **book and ledger → signals → quoter → risk gate**.

- **Quoter:** Avellaneda-Stoikov. Quotes centre on a reservation price that leans against
  inventory; the spread widens with realised volatility and never drops below fees.
- **Fair price:** microprice from other participants' liquidity only, so the agent never
  prices off its own quote.
- **Toxicity filter:** per-side markouts (how the price moved after our fills) widen and
  shrink a side that is being picked off.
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
| Sniper | Hits any agent quote that is stale by a tick |
| Adaptive spoofer | Learns which fake order fools the agent most (bandit) |

The true value moves through calm, normal, volatile and toxic regimes with news jumps,
and every aggressive trade moves it (permanent impact). Seven tuning scenarios and three
held-out ones (`heldout_high_vol`, `heldout_news_shocks`, `heldout_slow_feed`) combine these.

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

Mean PnL in price units over 8 seeds (± 95% CI); `out/report.md` has every metric.

| Scenario | Fixed spread | Agent, no filter | Agent, filter |
|---|---|---|---|
| noise | 0.6 ± 0.6 | 0.9 ± 0.6 | 1.2 ± 0.6 |
| mixed | 0.5 ± 0.3 | 1.3 ± 0.3 | 1.5 ± 0.2 |
| adaptive_adversaries | −2.5 ± 2.2 | −0.8 ± 0.8 | −0.2 ± 0.6 |
| heldout_high_vol | −0.5 ± 2.1 | −0.5 ± 0.7 | −0.2 ± 0.7 |
| heldout_news_shocks | 1.5 ± 6.8 | −3.2 ± 2.7 | −1.1 ± 1.9 |
| heldout_slow_feed | 0.6 ± 0.4 | 1.7 ± 0.4 | 1.6 ± 0.2 |

Against active adversaries, the filter loses less than no filter, with smaller drawdowns.
The intervals overlap, so these are consistent improvements, not proven ones. The fixed
spread's news-shock mean comes with about three times the drawdown and nine times the
inventory.

## Tuning

`python -m adversarial_agent.eval.tune --grid quoting|toxicity` grid-searches on tuning
scenarios with seeds 1000+ only; the report uses seeds 0–7, and held-out scenarios are
never tuned on. The objective is PnL minus half the max drawdown. Findings:

- The trade-flow signal lowered PnL in every tuning scenario, so toxicity uses markouts only.
- A post-fill guard lowered PnL at every size; it stays in the code, off by default.

## Limitations

- Not calibrated to real data; parameters are plausible, not fitted.
- The sniper sees the true value, and bots have no latency: deliberate worst cases.
- The agent sees only the top of the book, and the Avellaneda-Stoikov horizon is constant.
- Adverse selection comes from about a tenth of fills that look normal when they happen,
  so the filter widens quotes but never reaches the threshold that pulls a side.
- With 8 seeds, normal-approximation intervals are slightly narrow.
- Decision latency is CPython wall-clock time and depends on the machine.
