"""Prices, costs and contract terms from the running MetaTrader 5 terminal. Read-only; no account identity is kept."""
import datetime as dt
import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..instruments import INSTRUMENTS

log = logging.getLogger(__name__)
_SHIFT = 7 * 3600  # the server keeps New York time plus seven hours, so its day starts at the 17:00 New York close
SPEC_FIELDS = ("point", "trade_contract_size", "trade_tick_value", "trade_tick_size", "volume_min", "volume_step",
               "volume_max", "swap_mode", "swap_long", "swap_short", "swap_rollover3days", "trade_stops_level")


class TerminalError(RuntimeError):
    pass


def to_utc(server):
    """UTC epoch seconds from MT5 'epoch' seconds, which are the server's wall clock read as UTC."""
    wall = pd.to_datetime(np.asarray(server, "int64") - _SHIFT, unit="s")
    local = wall.tz_localize("America/New_York", ambiguous=np.zeros(len(wall), bool), nonexistent="shift_forward")
    return local.tz_convert("UTC").tz_localize(None).astype("datetime64[s]").astype("int64").to_numpy()


def to_server(utc):
    when = pd.to_datetime(np.asarray(utc, "int64"), unit="s", utc=True).tz_convert("America/New_York")
    return when.tz_localize(None).astype("datetime64[s]").astype("int64").to_numpy() + _SHIFT


def connect():
    """The MetaTrader5 module, attached to the terminal the owner logged in to."""
    import MetaTrader5 as terminal
    if not terminal.initialize(timeout=90_000):
        raise TerminalError(f"MT5 is not available: {terminal.last_error()}")
    return terminal


def _select(terminal, symbol):
    name = INSTRUMENTS[symbol].mt5
    if not name or not terminal.symbol_select(name, True):
        raise TerminalError(f"{symbol} is not offered by this account")
    return name


def read_spec(terminal, symbol):
    info = terminal.symbol_info(_select(terminal, symbol))
    return {k: getattr(info, k) for k in SPEC_FIELDS}


def save_spec(root, symbol, spec):
    path = Path(root) / "specs" / f"{symbol}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(spec, indent=1), encoding="utf-8")


def load_spec(root, symbol):
    return json.loads((Path(root) / "specs" / f"{symbol}.json").read_text(encoding="utf-8"))


def hourly_spread(ticks):
    """75th-percentile spread per UTC hour, as a price. Hours never seen get the worst hour."""
    hour = to_utc(ticks["time"]) // 3600 % 24
    spread = ticks["ask"] - ticks["bid"]
    ok = (ticks["bid"] > 0) & (spread >= 0)
    out = np.array([np.percentile(spread[ok & (hour == h)], 75) if (ok & (hour == h)).any() else np.nan
                    for h in range(24)])
    if np.isnan(out).all():
        raise TerminalError("no quotes to measure the spread from")
    return np.where(np.isnan(out), np.nanmax(out), out)


def measure_spread(terminal, symbol, days=20):
    """(hourly spread, mid price of the sample) from the last `days` days of quotes."""
    name = _select(terminal, symbol)
    end = dt.datetime.now(dt.UTC) + dt.timedelta(days=1)
    parts = []
    for d in range(days, -1, -1):
        got = terminal.copy_ticks_range(name, end - dt.timedelta(days=d + 1), end - dt.timedelta(days=d),
                                        terminal.COPY_TICKS_INFO)
        if got is not None and len(got):
            parts.append(got[["time", "bid", "ask"]][::5])
    if not parts:
        raise TerminalError(f"no recent quotes for {symbol}: {terminal.last_error()}")
    ticks = np.concatenate(parts)
    return hourly_spread(ticks), float(np.median(ticks["bid"]))


def pull_bars(terminal, store, symbol, first_year, last_year, hourly, price, wait=10):
    """Store 5-minute bid bars year by year. The bar's own spread field is the lowest of the bar and was recorded
    inconsistently over the years, so the measured hourly spread is used, scaled with price."""
    name, total = _select(terminal, symbol), 0
    for year in range(last_year, first_year - 1, -1):
        for _ in range(12):  # the terminal answers 'call failed' while it is still loading older history
            rates = terminal.copy_rates_range(name, terminal.TIMEFRAME_M5, dt.datetime(year, 1, 1, tzinfo=dt.UTC),
                                              dt.datetime(year, 12, 31, 23, 59, tzinfo=dt.UTC))
            if rates is not None:
                break
            time.sleep(wait)
        if rates is None or not len(rates):
            log.warning("%s %d: no bars (%s)", symbol, year, terminal.last_error())
            continue
        ts = to_utc(rates["time"])
        df = pd.DataFrame({k: rates[k] for k in ("open", "high", "low", "close")})
        df["ts"], df["volume"] = ts, rates["tick_volume"].astype(float)
        df["spread"] = hourly[ts // 3600 % 24] * df.close / price
        store.write("mt5", symbol, "5m", df)
        total += len(df)
        log.info("%s %d: %d bars", symbol, year, len(df))
    return total
