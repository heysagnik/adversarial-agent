"""Events delivered to the agent. Timestamps are integer microseconds."""

from dataclasses import dataclass

from adversarial_agent.core.types import RequestKind, Side


@dataclass(frozen=True, slots=True)
class BookUpdate:
    """Top of book, plus optional depth: (price, qty) levels from the best outward,
    the first matching the top. An empty side has px None and qty 0."""

    ts: int
    bid_px: int | None
    bid_qty: int
    ask_px: int | None
    ask_qty: int
    bid_depth: tuple[tuple[int, int], ...] = ()
    ask_depth: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Trade:
    ts: int
    px: int
    qty: int
    aggressor: Side


@dataclass(frozen=True, slots=True)
class Fill:
    """A fill of one of the agent's orders. fee is in cash units, positive when paid."""

    ts: int
    fill_id: int
    order_id: int
    side: Side
    px: int
    qty: int
    fee: int


@dataclass(frozen=True, slots=True)
class Ack:
    ts: int
    order_id: int
    request: RequestKind


@dataclass(frozen=True, slots=True)
class Reject:
    ts: int
    order_id: int
    request: RequestKind
    reason: str


@dataclass(frozen=True, slots=True)
class Timer:
    ts: int


Event = BookUpdate | Trade | Fill | Ack | Reject | Timer
