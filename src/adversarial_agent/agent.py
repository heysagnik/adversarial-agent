"""Market-making agent: adapter -> book and ledger -> signals -> strategy -> risk gate."""

from collections import Counter
from collections.abc import Callable

from adversarial_agent.book.ledger import Ledger
from adversarial_agent.book.market import MarketView
from adversarial_agent.book.own_orders import FillOutcome, OrderState, OwnOrders
from adversarial_agent.core.actions import Action, Cancel, PlaceLimit
from adversarial_agent.core.config import AgentConfig
from adversarial_agent.core.events import Ack, BookUpdate, Event, Fill, Reject, Timer, Trade
from adversarial_agent.core.types import RequestKind, Side
from adversarial_agent.risk.gate import RiskGate
from adversarial_agent.risk.monitor import RiskMonitor
from adversarial_agent.signals.fair import external_top, fair_price
from adversarial_agent.signals.flow import FlowImbalance
from adversarial_agent.signals.markouts import MarkoutTracker
from adversarial_agent.signals.volatility import EwmaVolatility
from adversarial_agent.strategy.quoter import Quote, QuoteInputs, Quoter
from adversarial_agent.strategy.toxicity import fill_guard, side_toxicity


class MarketMakerAgent:
    def __init__(self, config: AgentConfig, quoter: Quoter, clock: Callable[[], int]) -> None:
        self._config = config
        self._quoter = quoter
        self._clock = clock
        strat = config.strategy
        self.orders = OwnOrders()
        self.ledger = Ledger()
        self.market = MarketView()
        self.gate = RiskGate(config.risk)
        self.monitor = RiskMonitor(config.risk)
        self.volatility = EwmaVolatility(strat.vol_halflife_s, strat.initial_vol_ticks_per_sqrt_s)
        self.markouts = MarkoutTracker(strat.markout_horizon_us, strat.markout_halflife_fills)
        self.flow = FlowImbalance(strat.flow_halflife_s)
        self.fill_outcomes: Counter[FillOutcome] = Counter()
        self._next_order_id = 1
        self._last_fill_ts: dict[Side, int | None] = {Side.BUY: None, Side.SELL: None}
        self._fair: float | None = None
        self._fair_mid: float | None = None
        self._fair_ts: int | None = None

    def on_event(self, event: Event) -> list[Action]:
        now = self._clock()
        self._update_state(event, now)
        stale_after = self._config.risk.stale_after_us
        fair_stale = self._fair_ts is None or now - self._fair_ts > stale_after
        self.monitor.update_staleness(self.market.is_stale(now, stale_after) or fair_stale)
        self.monitor.update_equity(self.ledger.conservative_equity(self.market.best_bid, self.market.best_ask))
        proposed = self._cancel_all() if self.monitor.halted else self._requote()
        return self.gate.release(proposed, self.orders, self.ledger.position, self.market, self.monitor.halted)

    def _update_state(self, event: Event, now: int) -> None:
        match event:
            case BookUpdate():
                self.market.on_book(event)
                self._update_fair(event, now)
            case Trade():
                self.flow.on_trade(event)
            case Fill():
                self._on_fill(event)
            case Ack(request=RequestKind.PLACE):
                self.orders.on_place_ack(event.order_id)
            case Ack(request=RequestKind.CANCEL) | Reject():
                # A cancel ack, a rejected placement and a rejected cancel all mean the
                # exchange does not hold the order: fills are delivered in order, so any
                # fill for it has already arrived.
                self.orders.remove(event.order_id)
            case Timer():
                pass

    def _update_fair(self, top: BookUpdate, now: int) -> None:
        """Prices only from liquidity that is not ours. If our order is alone at the top of
        a side, the book says nothing about where others would trade, and pricing off our
        own quote feeds back into itself: the quote moves the mid, the mid moves the quote."""
        external = external_top(
            top,
            self.orders.resting_qty_at(Side.BUY, top.bid_px),
            self.orders.resting_qty_at(Side.SELL, top.ask_px),
        )
        if external is None or external.bid_px is None or external.ask_px is None:
            return
        mid = (external.bid_px + external.ask_px) / 2
        self._fair = fair_price(external, self._config.strategy.fair_imbalance_weight)
        self._fair_mid = mid
        self._fair_ts = now
        self.volatility.update(now, mid)
        self.markouts.on_mid(now, mid)

    def _on_fill(self, fill: Fill) -> None:
        outcome = self.orders.apply_fill(fill)
        self.fill_outcomes[outcome] += 1
        if outcome is FillOutcome.APPLIED:
            self.ledger.apply(fill)
            self.markouts.on_fill(fill)
            self._last_fill_ts[fill.side] = self._clock()
        elif outcome is not FillOutcome.DUPLICATE:
            # Our position no longer provably matches the exchange's; stop trading.
            self.monitor.kill(f"fill_{outcome.value}")

    def _cancel_all(self) -> list[Action]:
        return [Cancel(o.order_id) for o in self.orders.all() if o.state is not OrderState.PENDING_CANCEL]

    def _requote(self) -> list[Action]:
        top = self.market.top
        fair, mid = self._fair, self._fair_mid
        if top is None or top.bid_px is None or top.ask_px is None or fair is None or mid is None:
            return self._cancel_all()
        inputs = QuoteInputs(
            fair=fair,
            mid=mid,
            variance_per_s=self.volatility.variance_per_s,
            position=self.ledger.position,
            toxicity=side_toxicity(self.markouts.ewma, self.flow.value, self._config.strategy),
            best_bid=top.bid_px,
            best_ask=top.ask_px,
            fee_floor_ticks=self._config.fees.fee(round(fair), 1, is_maker=True),
            guard=fill_guard(self._last_fill_ts, self._clock(), self._config.strategy),
        )
        pair = self._quoter.quote(inputs)
        return self._reconcile(Side.BUY, pair.bid) + self._reconcile(Side.SELL, pair.ask)

    def _reconcile(self, side: Side, desired: Quote | None) -> list[Action]:
        """Leaves a matching resting order alone; otherwise cancels and replaces."""
        active = [o for o in self.orders.on_side(side) if o.state is not OrderState.PENDING_CANCEL]
        if desired is not None and len(active) == 1 and active[0].px == desired.px:
            return []
        actions: list[Action] = [Cancel(o.order_id) for o in active]
        desired = self._fit_to_limit(side, desired)
        if desired is not None:
            actions.append(PlaceLimit(self._next_order_id, side, desired.px, desired.qty))
            self._next_order_id += 1
        return actions

    def _fit_to_limit(self, side: Side, desired: Quote | None) -> Quote | None:
        """Shrinks the size to the room left under the limit. Orders about to be
        cancelled still count, because they can fill until the cancel is acknowledged."""
        if desired is None:
            return None
        risk = self._config.risk
        position = self.ledger.position
        if side is Side.BUY:
            room = risk.position_limit - self.orders.worst_case_long(position)
        else:
            room = risk.position_limit + self.orders.worst_case_short(position)
        qty = min(desired.qty, room, risk.max_order_qty)
        return Quote(desired.px, qty) if qty >= risk.min_order_qty else None
