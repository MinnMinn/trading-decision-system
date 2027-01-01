"""Which time may be used for what. Discovery picks, confirmation judges, sealed is opened once per method.

Time that earlier research already read can never be called sealed, whatever a method claims.
"""
from typing import NamedTuple

import pandas as pd

from .instruments import INSTRUMENTS


class SplitError(ValueError):
    pass


class Split(NamedTuple):
    discovery: tuple
    confirmation: tuple
    sealed: tuple  # (start, None): open-ended, it grows with time


def _t(day):
    return int(pd.Timestamp(day, tz="UTC").timestamp())


# The previous system read every index, metal and its own crypto pairs up to this day.
_PRIOR_READ = _t("2026-09-29")
EXPOSED_UNTIL = {
    i.symbol: _PRIOR_READ for i in INSTRUMENTS.values()
    if i.kind in ("metal", "index") or i.symbol in ("BTCUSD", "ETHUSD")
}

# Earlier pre-registered tests, kept so that a new result is read against them (5-minute CFD bars, real costs).
PRIOR_RESEARCH = [
    {"family": "single primitives, 30-120 min", "tests": 40, "outcome": "none confirmed; effects smaller than the spread"},
    {"family": "longer holds of the same primitives", "tests": 45, "outcome": "FVG retrace on XAUUSD and US500, +0.6 to +1.9 bp"},
    {"family": "daily momentum and shocks", "tests": 30, "outcome": "gold previous-day breakout with 20-day trend, +8 to +14 bp"},
    {"family": "volatility and range breakouts", "tests": 41, "outcome": "volatility breakout on gold and silver"},
    {"family": "transfer to other indices and metals", "tests": 27, "outcome": "none"},
    {"family": "session accumulation-manipulation-distribution", "tests": 24, "outcome": "none"},
    {"family": "holding the trend rules overnight", "tests": 9, "outcome": "none"},
]

_BY_KIND = {
    "forex": ("2022-01-01", "2024-01-01"),
    "crypto": ("2024-01-01", "2025-01-01"),
    "exposed": ("2023-01-01", "2026-09-29"),
}


def check_split(symbol, s):
    if not s.discovery[1] == s.confirmation[0] < s.confirmation[1] == s.sealed[0]:
        raise SplitError(f"{symbol}: layers must touch and be in order")
    if s.sealed[0] < EXPOSED_UNTIL.get(symbol, 0):
        raise SplitError(f"{symbol}: sealed time was already exposed to earlier research")
    return s


def split(symbol):
    kind = "exposed" if symbol in EXPOSED_UNTIL else INSTRUMENTS[symbol].kind
    confirm, sealed = map(_t, _BY_KIND[kind])
    return check_split(symbol, Split((0, confirm), (confirm, sealed), (sealed, None)))


def layer(symbol, ts):
    s = split(symbol)
    return "discovery" if ts < s.discovery[1] else "confirmation" if ts < s.confirmation[1] else "sealed"
