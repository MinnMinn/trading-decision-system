"""Closed 5-minute bars as they appear, joined to the stored history in memory."""
import json

import numpy as np
import pandas as pd

from ..data import mt5
from ..data.fetch import BadData, fetch
from ..data.store import COLUMNS
from ..instruments import INSTRUMENTS
from ..market import StoreMarket

COIN_URL = "https://fapi.binance.com/fapi/v1/klines?symbol={}&interval=5m&startTime={}&limit=1500"


def coin_bars(symbol, since, get=fetch):
    """The exchange's public bars of the same futures market that the history holds."""
    body = get(COIN_URL.format(INSTRUMENTS[symbol].binance, since * 1000), 2_000_000)
    rows = json.loads(body or b"null")
    if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 12 for r in rows):
        raise BadData(f"{symbol}: unexpected reply")
    a = np.array([[float(x) for x in r[:11]] for r in rows]).reshape(-1, 11)
    o, h, low, c, v, buy = a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5], a[:, 9]
    if not (np.isfinite(a).all() and (low > 0).all() and (h >= np.maximum(o, c)).all()
            and (low <= np.minimum(o, c)).all() and (v >= 0).all()):
        raise BadData(f"{symbol}: impossible prices")
    return pd.DataFrame({"ts": a[:, 0].astype("int64") // 1000, "open": o, "high": h, "low": low, "close": c,
                         "volume": v, "buy": buy, "sell": v - buy})


def terminal_bars(terminal, symbol, since):
    """Bars from the broker's terminal, oldest first."""
    name = mt5._select(terminal, symbol)
    count = 600
    while True:
        rates = terminal.copy_rates_from_pos(name, terminal.TIMEFRAME_M5, 0, count)
        if rates is None or not len(rates):
            raise mt5.TerminalError(f"{symbol}: no recent bars")
        ts = mt5.to_utc(rates["time"])
        if ts[0] <= since or count >= 50_000 or len(rates) < count:
            break
        count *= 4
    return pd.DataFrame({"ts": ts, **{k: rates[k] for k in ("open", "high", "low", "close")},
                         "volume": rates["tick_volume"].astype(float), "buy": np.nan, "sell": np.nan})


def source(terminal):
    def get(symbol, since):
        return coin_bars(symbol, since) if INSTRUMENTS[symbol].binance else terminal_bars(terminal, symbol, since)
    return get


class LiveMarket(StoreMarket):
    def __init__(self, root, get, since):
        super().__init__(root, keep=40, first=since)
        self.get = get

    def refresh(self, symbol, now):
        """Take in what closed since the last look. True when the bar that just closed is there."""
        newest = now // 300 * 300 - 300
        while (last := int(self.series(symbol, 2**40).bars.ts.iloc[-1])) < newest:
            new = self.get(symbol, last + 300)  # one reply may not reach the present
            new = new[(new.ts > last) & (new.ts <= newest)]
            if not len(new):
                break
            self._append(symbol, new.copy())
        return last == newest

    def _append(self, symbol, new):
        have = self.series(symbol, 2**40)
        bars = pd.concat([have.bars, self.priced(symbol, new)[COLUMNS]], ignore_index=True)
        fp = have.footprint
        if fp is not None:
            fp = fp.set_index("ts").reindex(bars.ts).reset_index()
        self._series[symbol] = have._replace(bars=bars, footprint=fp)
