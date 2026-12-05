from dataclasses import replace

from adversarial_agent.core.events import BookUpdate


def fair_price(top: BookUpdate, imbalance_weight: float) -> float | None:
    """Mid shifted toward the microprice by `imbalance_weight` (0 gives the mid, 1 the
    microprice). The microprice leans toward the thinner side, because a thin queue is
    more likely to be consumed and the price to move through it."""
    if top.bid_px is None or top.ask_px is None:
        return None
    mid = (top.bid_px + top.ask_px) / 2
    depth = top.bid_qty + top.ask_qty
    if depth == 0:
        return mid
    micro = (top.bid_px * top.ask_qty + top.ask_px * top.bid_qty) / depth
    return mid + imbalance_weight * (micro - mid)


def external_top(top: BookUpdate, own_bid_qty: int, own_ask_qty: int) -> BookUpdate | None:
    """Top of book with our own displayed quantity removed. None when either side
    consists only of our orders, since the next level is then unknown."""
    bid_qty = top.bid_qty - own_bid_qty
    ask_qty = top.ask_qty - own_ask_qty
    if bid_qty <= 0 or ask_qty <= 0:
        return None
    return replace(top, bid_qty=bid_qty, ask_qty=ask_qty)
