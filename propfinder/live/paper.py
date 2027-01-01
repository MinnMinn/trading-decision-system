"""Paper trades on prices that arrived after a method was chosen. The same orders and engine as the backtest."""
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from ..engine import NEVER
from ..files import write_json
from ..methods import library
from ..methods.context import partner
from ..methods.library import GRAMMAR


class Wish(NamedTuple):
    """An order a method wants to have in the market now."""
    method: str
    symbol: str
    side: int
    limit: float | None  # None: at the market
    stop: float
    target: float | None
    rr: float | None
    expires: int  # epoch; a resting order is withdrawn then
    max_hold: int  # seconds, 0 for no limit
    intraday: bool
    breakeven: float = 0.0
    trail: float = 0.0


WARM_UP = 120 * 86400  # enough for every filter that looks at daily bars


def _view(market, symbol, now):
    """Recent closed bars only, which is all a signal can depend on."""
    s = market.series(symbol, now - 299)
    first = int(np.searchsorted(s.bars.ts.to_numpy(), now - WARM_UP))
    fp = s.footprint
    return s._replace(bars=s.bars.iloc[first:].reset_index(drop=True),
                      footprint=None if fp is None else fp.iloc[first:].reset_index(drop=True))


def signals_now(market, spec, now):
    """Orders decided at the bar that closed at `now`."""
    out = []
    for symbol in spec["universe"]:
        s = _view(market, symbol, now)
        if not len(s.bars) or int(s.bars.ts.iloc[-1]) + 300 != now:
            continue
        pair = partner(symbol, lambda other: _view(market, other, now).bars)
        o = library.orders(spec, library.Context(s.bars, spec["tf"], s.footprint, pair))
        if o.side[-1]:
            r = library.rules(spec)
            number = lambda x: None if np.isnan(x) else float(x)  # noqa: E731
            out.append(Wish(GRAMMAR.method_id(spec), symbol, int(o.side[-1]), number(o.limit[-1]), float(o.stop[-1]),
                            number(o.target[-1]), number(o.rr[-1]), now + int(o.valid[-1]) * 300,
                            0 if r.max_hold == NEVER else r.max_hold * 300, r.intraday, r.breakeven, r.trail))
    return out


class Paper:
    """Recomputes each followed method from its start, so a restart or a late price never leaves a wrong record."""

    def __init__(self, market, folder):
        self.market, self.path = market, Path(folder) / "paper.json"
        self.book = json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}
        self._trades = {}

    def follow(self, id_, specs, start):
        if id_ not in self.book:
            self.book[id_] = {"start": int(start), "specs": specs, "stopped": None}
            write_json(self.path, self.book)

    def stop(self, id_, reason, now):
        self.book[id_]["stopped"] = {"at": int(now), "reason": reason}
        write_json(self.path, self.book)

    def active(self):
        return [i for i, b in self.book.items() if not b["stopped"]]

    def update(self, now):
        for id_, entry in self.book.items():
            parts = []
            end = min(now, entry["stopped"]["at"]) if entry["stopped"] else now
            for spec in entry["specs"]:
                for symbol in spec["universe"]:
                    s = self.market.series(symbol, end - 299)
                    first = int(np.searchsorted(s.bars.ts.to_numpy(), entry["start"] - WARM_UP))
                    bars = s.bars.iloc[first:].reset_index(drop=True)
                    if len(bars) < 300:
                        continue
                    fp = None if s.footprint is None else s.footprint.iloc[first:].reset_index(drop=True)
                    pair = partner(symbol, lambda other: self._since(other, entry["start"], end))  # noqa: B023
                    t = library.trades(spec, bars, s.costs, fp, start=entry["start"], pair=pair)
                    parts.append(t.assign(symbol=symbol, method=GRAMMAR.method_id(spec)))
            self._trades[id_] = (pd.concat(parts).sort_values(["entry_ts", "symbol"], ignore_index=True) if parts
                                 else pd.DataFrame(columns=["entry_ts", "exit_ts", "r", "reason", "symbol"]))

    def _since(self, symbol, start, end):
        bars = self.market.series(symbol, end - 299).bars
        return bars.iloc[int(np.searchsorted(bars.ts.to_numpy(), start - WARM_UP)):].reset_index(drop=True)

    def closed(self, id_):
        t = self._trades.get(id_)
        return pd.DataFrame(columns=["r"]) if t is None else t[t.reason != "end"].reset_index(drop=True)

    def open(self, id_):
        t = self._trades.get(id_)
        return pd.DataFrame(columns=["r"]) if t is None else t[t.reason == "end"].reset_index(drop=True)
