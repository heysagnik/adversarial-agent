from dataclasses import dataclass

from adversarial_agent.core.types import Side


@dataclass(frozen=True, slots=True)
class PlaceLimit:
    order_id: int
    side: Side
    px: int
    qty: int


@dataclass(frozen=True, slots=True)
class Cancel:
    order_id: int


Action = PlaceLimit | Cancel
