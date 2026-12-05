from collections.abc import Callable
from dataclasses import replace

from adversarial_agent.core.types import Side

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


def depth_fair(
    update: BookUpdate,
    own_qty_at: Callable[[Side, int | None], int],
    levels: int,
    decay: float,
    imbalance_weight: float,
) -> tuple[float, float] | None:
    """(fair, mid) from the first `levels` levels of others' liquidity on each side.

    The microprice generalised to depth: each side's size is summed with weight
    decay**k at the k-th level, so a wall of orders two ticks back still leans the fair
    price, but less than the same size at the touch. With levels=1 this is the microprice.
    Our own orders are removed level by level; a level that is only ours is skipped."""

    def external(side: Side, book: tuple[tuple[int, int], ...]) -> list[tuple[int, int]]:
        out = []
        for px, qty in book:
            qty -= own_qty_at(side, px)
            if qty > 0:
                out.append((px, qty))
        return out[:levels]

    bids = external(Side.BUY, update.bid_depth)
    asks = external(Side.SELL, update.ask_depth)
    if not bids or not asks:
        return None
    bid_px, ask_px = bids[0][0], asks[0][0]
    mid = (bid_px + ask_px) / 2
    bid_size = sum(qty * decay**k for k, (_, qty) in enumerate(bids))
    ask_size = sum(qty * decay**k for k, (_, qty) in enumerate(asks))
    micro = (bid_px * ask_size + ask_px * bid_size) / (bid_size + ask_size)
    return mid + imbalance_weight * (micro - mid), mid


def external_top(top: BookUpdate, own_bid_qty: int, own_ask_qty: int) -> BookUpdate | None:
    """Top of book with our own displayed quantity removed. None when either side
    consists only of our orders, since the next level is then unknown."""
    bid_qty = top.bid_qty - own_bid_qty
    ask_qty = top.ask_qty - own_ask_qty
    if bid_qty <= 0 or ask_qty <= 0:
        return None
    return replace(top, bid_qty=bid_qty, ask_qty=ask_qty)
