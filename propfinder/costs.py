"""What a trade costs, as fractions of price. The spread itself lives on the bars."""
from typing import NamedTuple

from .data.mt5 import load_spec
from .instruments import INSTRUMENTS


class Costs(NamedTuple):
    commission: float  # both sides together
    slip: float  # extra loss on market and stop fills, in spreads
    swap_long: float  # charged per night, never above zero
    swap_short: float
    triple: int  # weekday charged for three nights, Monday is 0


# Round trip. Third-party listings disagree, so the dearer figure is used until a demo fill shows the real one.
COMMISSION = {"forex": 5e-5, "metal": 2.8e-5, "index": 0.0, "crypto": 6.5e-4}
SLIP = 0.25
_POINTS, _INTEREST = 1, 5  # MT5 swap modes this account uses
_COIN_SWAP = -0.30 / 360  # the broker's yearly 30 % on both sides of every coin
COIN_SPREAD = 3e-4  # research-only coins have no broker spread to measure


def for_symbol(root, symbol, price):
    """`price` is the level at which the point-based swap was quoted."""
    kind = INSTRUMENTS[symbol].kind
    if INSTRUMENTS[symbol].mt5 is None:
        return Costs(COMMISSION[kind], SLIP, _COIN_SWAP, _COIN_SWAP, 4)
    spec = load_spec(root, symbol)
    if spec["swap_mode"] == _POINTS:
        swaps = [spec[k] * spec["point"] / price for k in ("swap_long", "swap_short")]
    elif spec["swap_mode"] == _INTEREST:
        swaps = [spec[k] / 100 / 360 for k in ("swap_long", "swap_short")]
    else:
        raise ValueError(f"{symbol}: swap mode {spec['swap_mode']} is not understood, so its cost is unknown")
    # A credit would rest on today's interest rates, which say nothing about the ten years before.
    swaps = [min(s, 0.0) for s in swaps]
    return Costs(COMMISSION[kind], SLIP, *swaps, (spec["swap_rollover3days"] - 1) % 7)
