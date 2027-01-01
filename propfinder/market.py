"""Hands out price history per symbol, never past the moment asked for."""
import hashlib
import time
from collections import OrderedDict
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from .costs import COIN_SPREAD, Costs, for_symbol
from .data.pull import complete
from .data.quality import dense_start, drop_phantom_closes, usable
from .data.store import Store
from .footprint import FOOTPRINT
from .instruments import INSTRUMENTS
from .methods.context import Context, partner
from .splits import split

FIRST = int(pd.Timestamp("2015-01-01", tz="UTC").timestamp())  # older spreads and volatility say little about today


class Series(NamedTuple):
    bars: pd.DataFrame
    footprint: pd.DataFrame | None
    costs: Costs


class _Recent(OrderedDict):
    """Keeps the few most recently used items."""

    def __init__(self, size):
        super().__init__()
        self.size = size

    def remember(self, key, make):
        if key not in self:
            self[key] = make()
            if len(self) > self.size:
                self.popitem(last=False)
        self.move_to_end(key)
        return self[key]


class Market:
    def __init__(self, keep=9):
        self._series, self._contexts, self._hash = _Recent(keep), _Recent(3), {}

    def split(self, symbol):
        return split(symbol)

    def _load(self, symbol):
        raise NotImplementedError

    def series(self, symbol, end):
        """Everything known about a symbol before epoch `end`."""
        whole = self._series.remember(symbol, lambda: self._load(symbol))
        n = int(np.searchsorted(whole.bars.ts.to_numpy(), end))
        fp = whole.footprint
        return Series(whole.bars.iloc[:n], None if fp is None else fp.iloc[:n], whole.costs)

    def context(self, symbol, tf, end):
        def make():
            s = self.series(symbol, end)
            return s, Context(s.bars, tf, s.footprint, partner(symbol, lambda other: self.series(other, end).bars))
        return self._contexts.remember((symbol, tf, end), make)

    def forget(self):
        """Drop everything held in memory, so that the next result is computed from the files again."""
        self._series.clear()
        self._contexts.clear()
        self._hash.clear()

    def data_hash(self, symbol, end):
        """Identifies the exact prices and costs a result was computed from."""
        if (symbol, end) not in self._hash:
            s = self.series(symbol, end)
            h = hashlib.sha256(s.bars.to_numpy(dtype="float64").tobytes())
            if s.footprint is not None:
                h.update(s.footprint.to_numpy(dtype="float64").tobytes())
            h.update(repr(tuple(map(float, s.costs))).encode())
            self._hash[symbol, end] = h.hexdigest()[:16]
        return self._hash[symbol, end]


class StoreMarket(Market):
    """The downloaded history: the broker's own bars, and the exchange's for coins."""

    def __init__(self, root="data/market", now=None, keep=9, first=FIRST):
        super().__init__(keep)
        self.root, self.first, self._complete = Path(root), first, set()
        self.now = now or int(time.time()) // 86400 * 86400  # one research day; the loop moves it on at midnight
        self.store, self.footprints = Store(self.root), Store(self.root, FOOTPRINT)

    def available(self, symbol, aggressor=False):
        """A coin counts only when all its months are here, or a result would depend on how far the download had got."""
        if INSTRUMENTS[symbol].binance:
            if symbol not in self._complete and complete(self.root, symbol):
                self._complete.add(symbol)
            return symbol in self._complete
        return not aggressor and symbol in self.store.symbols("mt5")

    def _load(self, symbol):
        inst = INSTRUMENTS[symbol]
        source = "binance" if inst.binance else "mt5"
        bars = self.store.read(source, symbol, "5m", start=self.first)
        bars = usable(bars, 300, time.time())
        bars = drop_phantom_closes(bars, inst.kind)
        begin = dense_start(bars, 300)
        if begin is None:
            raise FileNotFoundError(f"{symbol}: too few bars to test on")
        bars = bars[bars.ts >= begin].reset_index(drop=True)
        price, fp = float(bars.close.iloc[-1]), None
        if inst.mt5:
            price = float(np.load(self.root / "spreads" / f"{symbol}.npz")["price"])
        if inst.binance:
            bars = self.priced(symbol, bars)
            if symbol in self.footprints.symbols("binance"):
                fp = self.footprints.read("binance", symbol, "5m").set_index("ts").reindex(bars.ts).reset_index()
        return Series(bars, fp, for_symbol(self.root, symbol, price))

    def priced(self, symbol, bars):
        """Bars with the broker's spread of that hour, scaled with price."""
        if INSTRUMENTS[symbol].mt5:
            measured = np.load(self.root / "spreads" / f"{symbol}.npz")
            share = measured["hourly"][bars.ts.to_numpy() // 3600 % 24] / float(measured["price"])
        else:
            share = COIN_SPREAD
        bars["spread"] = bars.close * share
        return bars
