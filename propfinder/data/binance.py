"""Binance USD-M futures from the public archive: 5-minute klines with the taker side, and aggregated trades."""
import contextlib
import hashlib
import io
import tempfile
import zipfile

import numpy as np
import pandas as pd

from ..instruments import INSTRUMENTS
from .fetch import BadData, fetch

URL = "https://data.binance.vision/data/futures/um/{period}/{kind}/{sym}/{name}.zip"
TICK = np.dtype([("ts", "i8"), ("price", "f8"), ("qty", "f8"), ("buy", "?")])
KLINE_COLUMNS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
                 "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
AGG_COLUMNS = ["agg_trade_id", "price", "quantity", "first_trade_id", "last_trade_id", "transact_time",
               "is_buyer_maker"]
MAX_ZIP = 2_500_000_000
MAX_CSV = 12_000_000_000


def _csv(blob):
    """`blob` is the archive's bytes or an open file."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob) if isinstance(blob, bytes) else blob)
        info = z.infolist()
    except zipfile.BadZipFile as e:
        raise BadData("not a zip") from e
    if len(info) != 1 or info[0].file_size > MAX_CSV:
        raise BadData("expected one CSV of sane size")
    return z.open(info[0])


def _rows(blob, columns, use, chunksize):
    """Numeric chunks. Older files have no header line, newer ones do."""
    with _csv(blob) as fh:
        first = fh.readline().decode("utf-8", "replace").strip()
        if first.count(",") != len(columns) - 1:
            raise BadData(f"expected {len(columns)} columns")
        has_header = first.split(",")[0] == columns[0]
        fh.seek(0)
        try:
            yield from pd.read_csv(fh, names=columns, usecols=use, skiprows=int(has_header), chunksize=chunksize,
                                   dtype={c: "int64" if c.endswith("time") else "float64" for c in use
                                          if c != "is_buyer_maker"},
                                   true_values=["true", "True"], false_values=["false", "False"])
        except ValueError as e:
            raise BadData(f"unreadable row: {e}") from e


def klines(blob):
    df = pd.concat(_rows(blob, KLINE_COLUMNS, KLINE_COLUMNS[:6] + ["taker_buy_volume"], 1_000_000))
    return pd.DataFrame({
        "ts": df.open_time // 1000, "open": df.open, "high": df.high, "low": df.low, "close": df.close,
        "volume": df.volume, "spread": 0.0, "buy": df.taker_buy_volume, "sell": df.volume - df.taker_buy_volume})


def ticks(blob, chunksize=1_000_000):
    """Trades in file order as TICK arrays. `buy` means the aggressor bought."""
    for df in _rows(blob, AGG_COLUMNS, ["price", "quantity", "transact_time", "is_buyer_maker"], chunksize):
        out = np.empty(len(df), TICK)
        out["ts"] = df.transact_time // 1000
        out["price"], out["qty"] = df.price, df.quantity
        if df.is_buyer_maker.dtype != bool:
            raise BadData("is_buyer_maker is not a flag")
        out["buy"] = ~df.is_buyer_maker.to_numpy()
        if len(out) and not (out["price"].min() > 0 and out["qty"].min() >= 0 and np.isfinite(out["price"]).all()):
            raise BadData("values out of range")
        yield out


def url(kind, symbol, period):
    """`period` is YYYY-MM for a month or YYYY-MM-DD for a day."""
    sym = INSTRUMENTS[symbol].binance
    name = f"{sym}-5m-{period}" if kind == "klines" else f"{sym}-{kind}-{period}"
    return URL.format(period="monthly" if len(period) == 7 else "daily", kind=kind,
                      sym=f"{sym}/5m" if kind == "klines" else sym, name=name)


def download(kind, symbol, period):
    """A checksum-verified archive, or None when it is not published."""
    link = url(kind, symbol, period)
    body = fetch(link, MAX_ZIP, timeout=600)
    if body is None:
        return None
    want = fetch(link + ".CHECKSUM", 1000)
    if want is None or hashlib.sha256(body).hexdigest() != want.decode().split()[0]:
        raise BadData(f"checksum mismatch: {link}")
    return body


@contextlib.contextmanager
def trades_file(symbol, period):
    """The checksum-verified trades of a period as a temporary file, or None when they are not published."""
    link = url("aggTrades", symbol, period)
    with tempfile.TemporaryFile() as fh:
        got = fetch(link, MAX_ZIP, timeout=600, into=fh)
        if got is not None:
            want = fetch(link + ".CHECKSUM", 1000)
            if want is None or got != want.decode().split()[0]:
                raise BadData(f"checksum mismatch: {link}")
        yield None if got is None else fh


def pull_klines(store, symbol, period):
    body = download("klines", symbol, period)
    if body is None:
        return 0
    df = klines(body)
    store.write("binance", symbol, "5m", df)
    return len(df)
