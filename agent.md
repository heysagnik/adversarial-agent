# agent.md: Adversarial Market-Making Agent

Instructions for any coding agent working on this repository. Read this file fully before changing anything.

## 1. Project

Yubi Engineering Campus Challenge, Problem 3: an automated market-making agent that quotes profitably while resisting adverse selection and toxic order flow.

- **Deadline:** Sunday 6 December 2026, 5:00 PM IST (date assumed; confirm with the coordinator).
- **Code freeze:** Sunday 2:00 PM IST. No pushes to the submitted branch after the deadline.
- **Scoring:** correctness and invariants 35%, engineering 25%, performance and quantitative depth 20%, technical defense 20%.
- **Priority:** safety, then correctness, then clarity, then profit, then speed.

## 2. Mandates

- One command in `README.md` builds and runs everything on sample data within 3 minutes.
- Base image and all dependencies are pinned.
- Automated tests prove the invariants.
- No hardcoded answers, lookup tables or tuning to specific test scenarios.

## 3. Engineering plan

### 3.1 Defaults (assumptions, keep configurable)

| Item | Value |
|---|---|
| Language | Python, standard library preferred, pinned Docker image |
| Market | One instrument, limit order book, price-time priority |
| Units | Integer ticks (0.01) and lots |
| Fees | Maker 0, taker 2 bps |
| Position limit | ±100 lots, including open orders |
| Order size | 1–10 lots per side |
| Latency | 1–10 ms simulated with jitter; target p99 decision < 1 ms |
| Drawdown limit | 500 price units, calibrate in testing |
| Stale data | Cancel all after 500 ms without an update |
| End of run | Flatten inventory and charge the cost |
| Score proxy | Net PnL, drawdown, inventory exposure, Sharpe |

### 3.2 Layout

```
README.md  SUBMISSION.md  Dockerfile  Makefile  agent.md
src/adversarial_agent/
  core/      events, actions, config
  book/      order book, own orders, ledger
  signals/   fair price, volatility, markouts, flow imbalance
  strategy/  reservation price, spread, skew, size
  risk/      limits, stale data, kill switch
  sim/       matching engine, latency, fees, bots
  adapters/  simulator and future official API
  eval/      experiments, metrics, report
tests/       unit, property, fault, invariant
```

### 3.3 Interface

```python
class Agent(Protocol):
    def on_event(self, event: Event) -> list[Action]: ...
```

- Events: `BookUpdate`, `Trade`, `Fill`, `Ack`, `Reject`, `Timer`
- Actions: `PlaceLimit`, `Cancel`
- Flow: adapter → book and ledger → signals → strategy → risk gate → adapter
- Only the risk gate may release an order.

### 3.4 Strategy

1. Fair price from the imbalance-weighted mid; volatility from an exponentially weighted average.
2. Avellaneda-Stoikov style reservation price, skewed against inventory.
3. Spread from volatility, risk aversion and fill intensity, never below fees.
4. Toxicity per side from recent markouts and flow imbalance.
5. Widen, shrink or pull the toxic side.

No reinforcement learning in this submission.

### 3.5 Invariants

| Invariant | Required test |
|---|---|
| Worst-case position never exceeds the limit, including pending cancels | Random event sequences |
| No fill applied twice or beyond order quantity | Duplicate and replayed fills |
| Agent never crosses its own orders | Property test |
| Cash and inventory equal a rebuild from the fill log | Reconciliation test |
| Stale data or drawdown breach stops quoting and cancels | Fault injection |
| Same seed and input give identical output | Replay comparison |

### 3.6 Evaluation

- Opponents: noise, informed, momentum and spoofing bots, alone and mixed.
- Many seeds with confidence intervals; held-out scenarios are never used for tuning.
- Report PnL, drawdown, markouts, inventory, p50 and p99 latency, and the environment used.
- Compare against a fixed-spread baseline, with and without the toxicity filter.

### 3.7 Schedule (IST)

| When | Work | Gate |
|---|---|---|
| Fri 3–7 PM | Repo, Docker, `make run`, events | Clean container run |
| Fri 7 PM–midnight | Matching, ledger, risk gate | Invariant tests pass |
| Sat 9 AM–1 PM | Baseline quoter, metrics | Compared with fixed spread |
| Sat 2–8 PM | Bots, toxicity filter | Effect measured |
| Sat 8 PM–midnight | Held-out, fault and stress tests | No violations |
| Sun 9 AM–noon | Benchmarks, docs | Fresh clone runs under 3 minutes |
| Sun noon–2 PM | Final check, freeze, record SHA | Reviewer has access |
| Sun before 4 PM | Send submission | Receipt confirmed if possible |

If time runs short, cut tuning and extra bots, never invariant tests or documentation.

## 4. How the agent works

- Read the relevant code and tests before editing.
- Work in small steps that each leave the project runnable.
- State assumptions. Ask before changing scope, interfaces or invariants, or adding a dependency.
- Add or update tests with every behaviour change and run them before calling work done.
- Never weaken, skip or delete a test to make it pass.
- Report only results that were actually run. Never invent benchmarks.
- Report failures and known limitations plainly.
- Explain non-obvious design decisions so the developer can defend them live.

## 5. Code standards

- Readable names, small functions, one responsibility per module.
- Reuse existing code before adding new code; extract shared logic once it repeats.
- Type hints on public interfaces; immutable dataclasses for events and actions.
- No magic numbers: parameters live in config.
- No global mutable state. Inject clock and random generator.
- Integers for prices, quantities and cash.
- Handle errors explicitly; never swallow exceptions.
- No dead code, debug prints, commented-out code or speculative abstractions.

### Comments

- Comment only to explain why: a formula, assumption or non-obvious constraint.
- No comments restating the code, banner separators, changelogs, emojis or vague TODOs.
- Short docstrings on public interfaces where the name and types are not enough.

## 6. Git rules

- Never add `Co-Authored-By`, session links, "Generated with" lines or any agent attribution to commits or pull requests.
- Use the developer's configured Git identity; do not change it.
- Commit or push only when the developer asks.
- Small, focused commits with imperative messages, for example `Add inventory limit check`.
- Never commit secrets, generated output or large data files.
- Never force-push or rewrite shared history without approval.

## 7. Submission

- `SUBMISSION.md` follows the official 8-section template within 800 words.
- The AI Assistance Audit Log is mandatory: name every AI tool used and record at least one real flaw it produced, with the diagnosis and fix. Log these as they happen. The commit rules above do not remove this disclosure.
- Send the coordinator: name, roll number, problem number and title, repository URL and frozen commit SHA.

## 8. Definition of done

- Tests pass in a fresh container.
- The one-command run finishes within 3 minutes.
- Documentation matches actual behaviour.
- The diff contains nothing unrelated.
