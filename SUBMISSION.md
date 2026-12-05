# Submission

> Draft. The official 8-section template has not been applied yet; only the mandatory
> AI Assistance Audit Log is filled in, as flaws are logged when they happen.

## AI Assistance Audit Log

| Tool | Used for |
|---|---|
| Claude Code (Claude Sonnet 5.5) | Initial implementation of the engine, agent, tests and docs |

### Flaw 1: quotes priced off the agent's own orders

- **Symptom.** The first simulation run crashed with `ValueError: cannot convert float NaN to integer`
  in the quoter. Logged inputs showed a best ask near 1e177 and infinite variance.
- **Diagnosis.** The AI-written agent computed fair price from the raw top of book. When the
  agent's ask was the only ask, the mid included its own quote: a wider spread raised the
  ask, which raised the mid, which raised the realised variance, which widened the spread
  again until it overflowed.
- **Fix.** Fair price, volatility and markouts now use only liquidity that is not the agent's
  (`signals/fair.py::external_top`, `book/own_orders.py::resting_qty_at`). If a side is only
  ours, the fair price is not updated, and a fair price older than the stale threshold halts
  quoting. Covered by `test_external_top_ignores_side_that_is_only_ours` and the simulated
  invariant tests.

### Flaw 2: weak first draft of the fault tests

- **Symptom.** The first stale-data and drawdown tests passed but could not fail: one assertion
  was `cancels or not live_orders` evaluated on end-of-run state, and the drawdown test located
  the kill point with a condition that assumed its own conclusion.
- **Fix.** The test recorder now snapshots `halted`, `kill_reason` and uncancelled orders after
  every event, and the tests assert on every event inside the fault window. All invariant tests
  were then checked by deliberately breaking the code they guard (limit check, overfill check,
  dedupe, cancel on halt, self-cross check, seeding, drawdown kill); each break made a test fail.

### Flaw 3: tests coupled to default parameters

- **Symptom.** After tuning changed the defaults, two tests failed: the drawdown kill test
  never breached its 200 tick-lot limit because the tuned agent no longer lost that much, and
  the inventory-skew test saw a 0.8-tick skew vanish in rounding.
- **Diagnosis.** The AI-written tests used default strategy parameters, so they tested the
  current tuning rather than the property.
- **Fix.** The fault test injects the breach with a 1 tick-lot limit, and the strategy tests set
  their parameters explicitly. Assertions were unchanged.

### Flaw 4: terminal viewer silently dropped fills

- **Symptom.** In the first version of `adversarial_agent.view.watch`, printing every Nth tick showed only
  the fills from the printed tick; fills from skipped ticks vanished from the display.
- **Diagnosis.** Found on review of the first live run: the fill column was built from the
  printed snapshot alone.
- **Fix.** Fills from skipped ticks are carried to the next printed line, covered by
  `test_printer_paces_and_keeps_fills_from_skipped_ticks`.

### Flaw 5: replay charts grew without limit on hover

- **Symptom.** Reported by the developer: moving the cursor over the replay charts made them grow
  taller and taller. Reproduced in headless Chrome at a 1.5 pixel ratio: 30 mouse moves took each
  chart from 330px to 22,369,620px.
- **Diagnosis.** The AI-written canvas setup read the chart's height from its `height` attribute on
  every redraw, then set `canvas.height` to that times the pixel ratio, which rewrites the same
  attribute. On any screen with display scaling the height compounded on each redraw, and hover
  redraws on every mouse move. The AI's own browser check ran at a pixel ratio of 1, where the bug
  cannot appear.
- **Fix.** The design height is read once into `data-css-height` and reused. Verified at a 1.5 pixel
  ratio: heights stay 330, 130 and 130 after 30 moves.

### Flaw 6: a toxicity signal that lowered profit

- **Symptom.** The AI-designed filter scored toxicity from markouts and trade-flow imbalance; in
  `adaptive_adversaries` the filtered agent earned less than the unfiltered one (3.1 vs 5.2).
- **Diagnosis.** An ablation on tuning seeds showed the flow component lowered PnL in every
  tuning scenario: noise and spoofed trades move it, so it widened quotes when nothing toxic was
  happening. A counterparty breakdown showed the real losses come from about a tenth of fills
  (sniper and informed bots, about -2.7 ticks per lot), which the flow signal could not isolate.
  The AI's next idea, a post-fill guard, was also tested and also lowered PnL.
- **Fix.** Flow weight set to 0 by the tuning grid (`adversarial_agent.eval.tune --grid toxicity`); the guard
  kept off by default and documented as a negative result in `README.md`.
