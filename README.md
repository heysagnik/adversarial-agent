# adversarial-agent: an adversarial market-making agent

Yubi Engineering Campus Challenge, Problem 3. A market maker that quotes a single
instrument in a simulated limit order book, skews against inventory and widens, shrinks
or pulls a side when its fills look toxic. Python 3.12 standard library only.

## Run

```sh
make run
```

This builds the pinned image, runs the test suite and then the full evaluation (10
scenarios × 3 strategies × 8 seeds × 30 simulated seconds). The report is written to
`out/report.md` and per-run data to `out/runs.json`. The command exits non-zero if any
test fails or any run breaks an invariant.

Measured on a Windows 11 laptop with Docker Desktop 29.10.1: 97 s with a cold
image cache (45 s of it the build and base-image pull), 48 s for a no-cache rebuild. The
container's results match the native Windows run exactly.

Without `make` (for example on Windows):

```sh
docker build -t adversarial-agent:local .
docker run --rm -v "$PWD/out:/app/out" adversarial-agent:local
```

Without Docker, using Python 3.12:

```sh
PYTHONPATH=src python -m unittest discover -s tests -t .
PYTHONPATH=src python -m adversarial_agent --seeds 8 --duration 30 --out out
```

## Watching a run

```sh
PYTHONPATH=src python -m adversarial_agent.view.watch --scenario adaptive_adversaries --speed 5
PYTHONPATH=src python -m adversarial_agent.view.replay --scenario regime_switching --out out/replay.html
```

`watch` streams the run to the terminal as it happens, paced to `--speed` simulated
seconds per real second: regime, true value, market and agent quotes, an inventory bar,
PnL and fills. `replay` writes a self-contained HTML page (no network, no libraries)
with play, pause, speed and scrubbing; hovering shows every value at that moment. Both
accept `--scenario`, `--strategy` and `--seed`.

## The dynamic market

The simulator is not a single steady market:

- **Regimes.** A run moves between regimes (for example calm, normal, volatile and toxic
  burst). Each scales the true price's volatility and how often noise and informed
  traders arrive, and lasts an exponentially distributed time before switching.
- **News jumps.** Sudden price jumps arrive at random, which a slow quote cannot avoid.
- **Sniper.** Sees the agent's own resting orders and the true value, and hits any agent
  quote that is stale by at least one tick, using an immediate-or-cancel order at that
  price so it trades only with the agent.
- **Adaptive spoofer.** Learns which fake-order side and size fools the market maker
  most (an epsilon-greedy bandit scored by the profit of its follow-up trade), so it
  adapts to whatever strategy it faces.

| Scenario | What it adds |
|---|---|
| `noise`, `informed`, `momentum`, `spoofing`, `mixed` | One steady regime, fixed bot mixes |
| `regime_switching` | Mixed bots in a calm / normal / volatile / toxic-burst cycle with news jumps |
| `adaptive_adversaries` | Sniper and adaptive spoofer in the same regime cycle |
| `heldout_high_vol`, `heldout_slow_feed` | Held out: doubled volatility; slower feed and liquidity provider |
| `heldout_news_shocks` | Held out: frequent large jumps, news regimes, sniper and adaptive spoofer |

Steady scenarios draw exactly the same random numbers as before regimes existed, so
their results did not change when this was added.

## Layout

| Path | Responsibility |
|---|---|
| `src/adversarial_agent/core` | Events, actions, the `Agent` protocol and all configuration |
| `src/adversarial_agent/book` | Own-order tracking, ledger, the agent's market view |
| `src/adversarial_agent/signals` | Fair price, volatility, markouts, flow imbalance |
| `src/adversarial_agent/strategy` | Avellaneda-Stoikov quoter, fixed-spread baseline, toxicity scoring |
| `src/adversarial_agent/risk` | Risk gate (the only path out) and kill switch |
| `src/adversarial_agent/agent.py` | Wires the pipeline: book and ledger → signals → strategy → risk gate |
| `src/adversarial_agent/sim` | Matching engine, latency, bots, event loop |
| `src/adversarial_agent/sim/regimes.py` | Regime timeline and the regime-driven true price with jumps |
| `src/adversarial_agent/eval` | Scenarios, metrics, report, tuning, `python -m adversarial_agent` entry point |
| `src/adversarial_agent/view` | Live terminal stream and HTML replay |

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
| Same seed gives identical output | `tests/test_determinism.py` |

Each invariant test was checked by breaking the code it protects and confirming that the
test fails.

## Tuning

`PYTHONPATH=src python -m adversarial_agent.eval.tune --seeds 3` grid-searches risk aversion, horizon,
fill intensity and the toxicity pull threshold on the five tuning scenarios only, with
seeds 1000+ (the report uses 0–7). The objective is mean PnL minus half the mean max
drawdown. It chose risk aversion 0.02, horizon 1 s and intensity 0.5, which are now the
defaults. The held-out scenarios were run only after the defaults were fixed. The
regime and adaptive scenarios were added after tuning and have not been tuned on.

## Does the toxicity filter work?

Partly, and the reason is measured rather than guessed. Tagging every agent fill with its
counterparty (Avellaneda-Stoikov without the filter, tuning seeds, markout in ticks per lot):

| Counterparty | Share of our volume | Markout at 100 ms | At 1 s |
|---|---|---|---|
| Noise traders | about 60-75% | +1.8 to +2.2 | +1.8 to +2.3 |
| Spoofers | 10-30% | +1.0 | +1.0 to +1.2 |
| Sniper and informed bots | about 10-13% | -0.1 to -0.6 | -2.6 to -2.8 |

Adverse selection is real but concentrated in about a tenth of the fills. At the moment of
the fill they look like any other, so an averaged signal stays positive and rarely fires.
What `adversarial_agent.eval.tune --grid toxicity` found on tuning data:

- **The trade-flow signal hurt in every tuning scenario.** Noise and spoofed trades move it, so it
  widened quotes at the wrong times. Its weight is now 0; only markouts score toxicity.
- **A fill guard (step a side back right after it is filled) hurt at every size tried.** The first
  hit from an informed trader is the expensive one, and the guard only protects later ones, while
  it costs many profitable noise fills. It stays in the code, off by default
  (`fill_guard_ticks = 0`), as a tested negative result.
- **The markout-only filter** was best on tuning data. In the competitive market (report seeds)
  it beats no filter where adversaries are active: `adaptive_adversaries` -0.2 vs -0.8,
  `heldout_news_shocks` -1.1 vs -3.2, `heldout_high_vol` -0.2 vs -0.5, each with a lower
  drawdown. Intervals still overlap, so these are consistent improvements, not proven ones.
  The counterparty table above was measured before the competing market maker was added.

The filter's main protection is therefore not filtering: it is the Avellaneda-Stoikov spread,
which widens with realised volatility, and the inventory skew, which together keep the
toxic tenth from turning the book unprofitable.

## How realistic is the market?

The market includes three features added to answer the obvious objections to an easy market:

- **A competing market maker** quotes one tick either side of a value that is only 100 ms stale,
  skews against its own inventory and caps its position. The median spread fell from about 6 ticks
  to 3, and it takes 65-80% of the noise flow, leaving the agent about 11-12%.
- **Permanent price impact:** every aggressive lot moves the true value 0.05 ticks its way.
- **The liquidity provider keeps its queue place.** It cancels only levels whose price changed,
  and its sizes vary.

Deliberate simplifications, stated so they are not mistaken for oversights:

- **Not calibrated to real data.** Tick size, volatility, trade rates and sizes are plausible
  values, not fitted to any stock.
- **The sniper sees the true value and our orders.** It is a worst case on purpose.
- **Bots act with no latency; the agent has 1-10 ms.** Fast competitors exist, so this errs
  against the agent.

The more competitive market cut profits by roughly a factor of five to ten, so the absolute
numbers should be read relative to the baselines, not as expected real returns.

## Known limitations

- The agent sees only the top of the book, not depth.
- The Avellaneda-Stoikov horizon is a constant rather than time to close.
- Confidence intervals use a normal approximation; with 8 seeds they are slightly narrow.
- Decision latency is wall-clock time inside `on_event` in CPython, excluding simulated
  network latency, so it depends on the machine; the environment is recorded in the report.
- The toxicity pull threshold never triggered in the tuning grid: in these scenarios
  toxicity widens and shrinks quotes but never reaches the level that pulls a side.
- The markout weight (0.6) is below the pull threshold (0.8), so the filter widens and
  shrinks quotes but never pulls a side entirely.
- The replay page was checked by rendering a screenshot; play, pause and scrubbing
  were not exercised by an automated browser test.
- The fixed-spread baseline still has the highest mean PnL in noise, spoofing and mixed
  flow, at roughly twice the inventory and drawdown of Avellaneda-Stoikov.
