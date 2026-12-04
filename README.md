# Adversarial market-making agent

Yubi Engineering Campus Challenge, Problem 3. A market maker that quotes a single
instrument in a simulated limit order book, skews against inventory and widens, shrinks
or pulls a side when its fills look toxic. Python 3.12 standard library only.

## Run

```sh
make run
```

This builds the pinned image, runs the test suite and then the full evaluation (7
scenarios × 3 strategies × 8 seeds × 30 simulated seconds). The report is written to
`out/report.md` and per-run data to `out/runs.json`. The command exits non-zero if any
test fails or any run breaks an invariant.

Without `make` (for example on Windows):

```sh
docker build -t adversarial-mm:local .
docker run --rm -v "$PWD/out:/app/out" adversarial-mm:local
```

Without Docker, using Python 3.12:

```sh
PYTHONPATH=src python -m unittest discover -s tests -t .
PYTHONPATH=src python -m mm --seeds 8 --duration 30 --out out
```

## Layout

| Path | Responsibility |
|---|---|
| `src/mm/core` | Events, actions, the `Agent` protocol and all configuration |
| `src/mm/book` | Own-order tracking, ledger, the agent's market view |
| `src/mm/signals` | Fair price, volatility, markouts, flow imbalance |
| `src/mm/strategy` | Avellaneda-Stoikov quoter, fixed-spread baseline, toxicity scoring |
| `src/mm/risk` | Risk gate (the only path out) and kill switch |
| `src/mm/agent.py` | Wires the pipeline: book and ledger → signals → strategy → risk gate |
| `src/mm/sim` | Matching engine, latency, bots, event loop |
| `src/mm/eval` | Scenarios, metrics, report, `python -m mm` entry point |

## Units

Prices are integer ticks (0.01), quantities integer lots, cash integer tick-lots
(1 tick-lot = 0.01 price units), time integer microseconds. Fees are rounded up to whole
tick-lots so they are never understated. Signals (fair price, volatility) are floats;
every price sent to the exchange is an integer.

## Design decisions

- **Worst-case exposure.** The gate counts every order that could still fill, including
  ones whose cancel is in flight, so `position + open buys ≤ limit` holds on the
  exchange's own records even when acknowledgements are late.
- **Pricing from others' liquidity only.** Fair price and volatility ignore our own
  displayed size. When our order is alone at the top of a side, the agent does not
  update its fair price; if that persists past the stale threshold it halts. Without
  this, the quote moves the mid, which moves the quote (see the audit log in `SUBMISSION.md`).
- **Fill validation.** Fills are deduplicated by fill id. A fill for an unknown order,
  on the wrong side, or beyond the remaining quantity is not applied, and it latches the
  kill switch because our position may no longer match the exchange.
- **Message ordering.** Each direction of the simulated link is FIFO, as over TCP, so a
  fill always arrives before a cancel ack or reject for the same order. The agent relies
  on this when it drops an order on a cancel reject.
- **Realised variance estimator.** Squared mid moves are summed with exponential time
  decay, which stays finite when two updates share a timestamp.
- **Adverse selection source.** The background liquidity provider quotes around a
  fundamental delayed by `lp_lag_us`; the informed bot sees the current fundamental. Anyone
  quoting near the stale price is picked off, which is what the toxicity filter has to detect.
- **Flattening.** At the end of a run the remaining position is valued by walking the
  real book at the taker fee, with a penalty for any quantity beyond visible depth.

## Invariants and their tests

| Invariant | Test |
|---|---|
| Worst-case position within limit, pending cancels included | `tests/test_invariants.py` (random event sequences; simulated adversarial flow checked against exchange records), `tests/test_risk_gate.py` |
| No fill applied twice or beyond order quantity | `tests/test_fills.py`, fuzzed duplicates and overfills in `tests/test_invariants.py` |
| Never crosses its own orders | `tests/test_risk_gate.py`, `tests/test_invariants.py` |
| Cash and inventory equal a rebuild from the fill log and the exchange | `tests/test_invariants.py::SimulatedMarketTest::test_ledger_reconciles_with_exchange_and_fill_log` |
| Stale data or drawdown stops quoting and cancels | `tests/test_faults.py` |
| Same seed gives identical output | `tests/test_replay.py` |

Each invariant test was checked by breaking the code it protects and confirming that the
test fails.

## Tuning

`PYTHONPATH=src python -m mm.eval.tune --seeds 3` grid-searches risk aversion, horizon,
fill intensity and the toxicity pull threshold on the five tuning scenarios only, with
seeds 1000+ (the report uses 0–7). The objective is mean PnL minus half the mean max
drawdown. It chose risk aversion 0.02, horizon 1 s and intensity 0.5, which are now the
defaults. The held-out scenarios were run only after the defaults were fixed.

## Known limitations

- The agent sees only the top of the book, not depth.
- The Avellaneda-Stoikov horizon is a constant rather than time to close.
- Confidence intervals use a normal approximation; with 8 seeds they are slightly narrow.
- Decision latency is wall-clock time inside `on_event` in CPython, excluding simulated
  network latency, so it depends on the machine; the environment is recorded in the report.
- The toxicity pull threshold never triggered in the tuning grid: in these scenarios
  toxicity widens and shrinks quotes but never reaches the level that pulls a side.
- The fixed-spread baseline still has the highest mean PnL in noise, spoofing and mixed
  flow, at roughly twice the inventory and drawdown of Avellaneda-Stoikov.
