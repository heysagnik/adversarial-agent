"""Fits the simulator's market parameters to a file of real trades.

Input: a CSV with a header and columns `timestamp_s,price,qty,side` (side is `buy` or
`sell`, the aggressor). Output: JSON with the fitted values, which
`python -m adversarial_agent --calibration FILE` turns into an extra held-out scenario.

What a trade file can identify, and how:

- tick size: the largest step every price change is a multiple of;
- volatility: standard deviation of a mid estimate over fixed bins, scaled to one second,
  in ticks. The mid estimate is the average of the last buyer-initiated price (near the
  ask) and the last seller-initiated price (near the bid) in the bin, which cancels the
  bid-ask bounce that inflates last-price volatility;
- order arrival rate: aggressive orders per second, counting prints that share a
  timestamp and side as one order (a sweep through several levels);
- order size: mean size, matched by the uniform 1..max size of the noise traders.

What it cannot identify: who is informed, quote lags and the book's depth. Those stay
at the simulator's defaults, so a calibrated scenario is only partly real.
"""

import argparse
import csv
import json
import math
import statistics
import sys
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


@dataclass(frozen=True)
class TradeRow:
    ts_s: float
    price: float
    qty: float
    side: str


def read_trades(path: Path) -> list[TradeRow]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = [TradeRow(float(r["timestamp_s"]), float(r["price"]), float(r["qty"]), r["side"].strip().lower())
                for r in csv.DictReader(f)]
    return sorted(rows, key=lambda r: (r.ts_s, r.side, r.price, r.qty))


def tick_size(prices: list[float]) -> float:
    """Greatest common step of the price changes, at a precision of 1e-8."""
    steps = {Fraction(round(abs(b - a) * 1e8), 10**8) for a, b in zip(prices, prices[1:]) if b != a}
    if not steps:
        raise ValueError("prices never change; tick size cannot be identified")
    tick = Fraction(0)
    for step in steps:
        tick = Fraction(math.gcd(tick.numerator * step.denominator, step.numerator * tick.denominator),
                        tick.denominator * step.denominator) if tick else step
    return float(tick)


def calibrate(trades: list[TradeRow], bin_s: float = 5.0) -> dict[str, float]:
    if len(trades) < 20:
        raise ValueError("need at least 20 trades")
    duration = trades[-1].ts_s - trades[0].ts_s
    if duration < 4 * bin_s:
        raise ValueError(f"need at least {4 * bin_s} s of trades")
    tick = tick_size([t.price for t in trades])

    last: dict[int, dict[str, float]] = {}
    for t in trades:
        last.setdefault(int((t.ts_s - trades[0].ts_s) // bin_s), {})[t.side] = t.price
    bins = [statistics.fmean(last[i].values()) for i in sorted(last)]
    vol = statistics.stdev(b - a for a, b in zip(bins, bins[1:])) / math.sqrt(bin_s) / tick

    orders: dict[tuple[float, str], float] = {}
    for t in trades:
        orders[(t.ts_s, t.side)] = orders.get((t.ts_s, t.side), 0.0) + t.qty
    mean_size = statistics.fmean(orders.values())
    return {
        "tick_size": tick,
        "fundamental_vol_ticks_per_sqrt_s": round(vol, 3),
        "order_rate_per_s": round(len(orders) / duration, 3),
        "mean_order_qty": round(mean_size, 3),
        "noise_max_qty": max(1, round(2 * mean_size - 1)),
        "trades": len(trades),
        "duration_s": round(duration, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="adversarial_agent.eval.calibrate", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trades", type=Path)
    parser.add_argument("--bin", type=float, default=5.0, help="seconds per volatility bin")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    fitted = calibrate(read_trades(args.trades), args.bin)
    text = json.dumps(fitted, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
