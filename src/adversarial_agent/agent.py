"""The market-making agent. Every event runs the same five stages:

1. state     own orders, ledger and the latest book
2. signals   fair price, volatility, toxicity (SignalEngine)
3. safety    staleness and drawdown checks; halted means cancel everything
4. decision  the quoter turns signals and inventory into wanted quotes
5. execution the order manager diffs wanted against resting orders, and the risk gate
             releases only actions that keep every invariant
"""

from collections import Counter
from collections.abc import Callable

from adversarial_agent.book.ledger import Ledger
from adversarial_agent.book.market import MarketView
from adversarial_agent.book.own_orders import FillOutcome, OwnOrders
from adversarial_agent.core.actions import Action
from adversarial_agent.core.config import AgentConfig
from adversarial_agent.core.events import Ack, BookUpdate, Event, Fill, Reject, Timer, Trade
from adversarial_agent.core.types import RequestKind
from adversarial_agent.execution.order_manager import OrderManager
from adversarial_agent.risk.gate import RiskGate
from adversarial_agent.risk.monitor import RiskMonitor
from adversarial_agent.signals.engine import SignalEngine
from adversarial_agent.strategy.placement import place
from adversarial_agent.strategy.quoter import QuoteInputs, Quoter


class MarketMakerAgent:
    def __init__(self, config: AgentConfig, quoter: Quoter, clock: Callable[[], int]) -> None:
        self._config = config
        self._quoter = quoter
        self._clock = clock
        self.orders = OwnOrders()
        self.ledger = Ledger()
        self.market = MarketView()
        self.signals = SignalEngine(config.strategy, self.orders.resting_qty_at)
        self.execution = OrderManager(self.orders, config.risk, config.strategy.requote_tolerance_ticks)
        self.gate = RiskGate(config.risk)
        self.monitor = RiskMonitor(config.risk)
        self.fill_outcomes: Counter[FillOutcome] = Counter()

    def on_event(self, event: Event) -> list[Action]:
        now = self._clock()
        self._update(event, now)
        self._check_safety(now)
        proposed = self.execution.cancel_all() if self.monitor.halted else self._decide(now)
        return self.gate.release(proposed, self.orders, self.ledger.position, self.market, self.monitor.halted)

    def _update(self, event: Event, now: int) -> None:
        match event:
            case BookUpdate():
                self.market.on_book(event)
                self.signals.on_book(event, now)
            case Trade():
                self.signals.on_trade(event)
            case Fill():
                self._on_fill(event, now)
            case Ack(request=RequestKind.PLACE):
                self.orders.on_place_ack(event.order_id)
            case Ack(request=RequestKind.CANCEL) | Reject():
                # A cancel ack, a rejected placement and a rejected cancel all mean the
                # exchange does not hold the order: fills are delivered in order, so any
                # fill for it has already arrived.
                self.orders.remove(event.order_id)
            case Timer():
                pass

    def _on_fill(self, fill: Fill, now: int) -> None:
        outcome = self.orders.apply_fill(fill)
        self.fill_outcomes[outcome] += 1
        if outcome is FillOutcome.APPLIED:
            self.ledger.apply(fill)
            self.signals.on_own_fill(fill, now)
        elif outcome is not FillOutcome.DUPLICATE:
            # Our position no longer provably matches the exchange's; stop trading.
            self.monitor.kill(f"fill_{outcome.value}")

    def _check_safety(self, now: int) -> None:
        stale_after = self._config.risk.stale_after_us
        stale = self.market.is_stale(now, stale_after) or self.signals.is_stale(now, stale_after)
        self.monitor.update_staleness(stale)
        self.monitor.update_equity(self.ledger.conservative_equity(self.market.best_bid, self.market.best_ask), now)

    def _decide(self, now: int) -> list[Action]:
        top = self.market.top
        signals = self.signals.snapshot(now)
        if top is None or top.bid_px is None or top.ask_px is None or signals is None:
            return self.execution.cancel_all()
        wanted = self._quoter.quote(
            QuoteInputs(
                fair=signals.fair,
                mid=signals.mid,
                variance_per_s=signals.variance_per_s,
                position=self.ledger.position,
                toxicity=signals.toxicity,
                best_bid=top.bid_px,
                best_ask=top.ask_px,
                fee_floor_ticks=self._config.fees.fee(round(signals.fair), 1, is_maker=True),
                guard=signals.guard,
                horizon_s=signals.horizon_s,
            )
        )
        wanted = place(wanted, signals.fair, signals.ext_bid, signals.ext_ask, self._config.strategy)
        return self.execution.reconcile(wanted, self.ledger.position)
