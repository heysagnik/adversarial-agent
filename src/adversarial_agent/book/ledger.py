"""Cash and inventory from applied fills. Cash is integer tick-lots."""

from dataclasses import dataclass

from adversarial_agent.core.events import Fill


@dataclass(frozen=True)
class Balances:
    cash: int
    position: int
    fees: int


class Ledger:
    def __init__(self) -> None:
        self.cash = 0
        self.position = 0
        self.fees = 0
        self.fills: list[Fill] = []

    def apply(self, fill: Fill) -> None:
        self.fills.append(fill)
        self.position += fill.side.sign * fill.qty
        self.cash -= fill.side.sign * fill.px * fill.qty + fill.fee
        self.fees += fill.fee

    def balances(self) -> Balances:
        return Balances(self.cash, self.position, self.fees)

    def conservative_equity(self, bid_px: int | None, ask_px: int | None) -> int | None:
        """Marks a long at the bid and a short at the ask, so equity is never overstated
        by the spread. None when the needed side of the book is empty."""
        if self.position == 0:
            return self.cash
        mark = bid_px if self.position > 0 else ask_px
        if mark is None:
            return None
        return self.cash + self.position * mark

    @staticmethod
    def rebuild(fills: list[Fill]) -> Balances:
        ledger = Ledger()
        for fill in fills:
            ledger.apply(fill)
        return ledger.balances()
