"""Where to stand in the queue, separate from what price the model thinks is fair.

The quoting model says the most aggressive price worth trading at. Placement decides
whether to use all of it: stepping in front of the best price wins flow from the queue,
but that flow is the least profitable, because the price was only just worth improving.
Measured in the simulator, fills from orders placed inside the spread earned about 0 to
-0.35 ticks per lot, against +0.3 to +1.5 for orders joining or behind the best price.
"""

from adversarial_agent.core.config import StrategyConfig
from adversarial_agent.strategy.quoter import Quote, QuotePair


def place(wanted: QuotePair, fair: float, ext_bid: int | None, ext_ask: int | None, cfg: StrategyConfig) -> QuotePair:
    """Joins the best external price instead of improving it when the edge is too thin.
    Only ever makes a quote less aggressive, so it cannot add risk."""
    min_edge = cfg.improve_min_edge_ticks
    if min_edge is None:
        return wanted
    bid, ask = wanted.bid, wanted.ask
    if bid is not None and ext_bid is not None and bid.px > ext_bid and fair - bid.px < min_edge:
        bid = Quote(ext_bid, bid.qty)
    if ask is not None and ext_ask is not None and ask.px < ext_ask and ask.px - fair < min_edge:
        ask = Quote(ext_ask, ask.qty)
    return QuotePair(bid, ask)
