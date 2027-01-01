"""Dukascopy minute candles (bid and ask), used to cross-check the broker's forex history. The host throttles hard."""
import lzma

import numpy as np
import pandas as pd

from ..instruments import INSTRUMENTS
from .fetch import BadData, fetch

ROW = np.dtype([("s", ">i4"), ("open", ">i4"), ("close", ">i4"), ("low", ">i4"), ("high", ">i4"), ("volume", ">f4")])
MAX_RAW = 1440 * ROW.itemsize
URL = "https://datafeed.dukascopy.com/datafeed/{}/{:04d}/{:02d}/{:02d}/{}_candles_min_1.bi5"


def _unpack(blob):
    try:
        raw = lzma.LZMADecompressor().decompress(blob, max_length=MAX_RAW + 1)
    except lzma.LZMAError as e:
        raise BadData("not LZMA") from e
    if len(raw) > MAX_RAW or len(raw) % ROW.itemsize:
        raise BadData(f"{len(raw)} bytes is not a day of minute candles")
    rows = np.frombuffer(raw, ROW)
    if len(rows) and (rows["s"].min() < 0 or rows["s"].max() >= 86400 or rows["low"].min() <= 0):
        raise BadData("values out of range")
    return rows[rows["volume"] > 0]  # a minute without volume is filler, not a traded minute


def bars(bid_blob, ask_blob, day, scale, step):
    """Bid bars of `step` seconds for the UTC day starting at `day`, spread from the ask side."""
    bid, ask = _unpack(bid_blob), _unpack(ask_blob)
    _, i, j = np.intersect1d(bid["s"], ask["s"], return_indices=True)
    bid, ask = bid[i], ask[j]
    minute = pd.DataFrame({k: bid[k].astype(float) / scale for k in ("open", "high", "low", "close")})
    minute["volume"] = bid["volume"].astype(float)
    minute["spread"] = np.maximum(ask["close"].astype(float) / scale - minute.close, 0)
    minute["ts"] = day + bid["s"].astype("int64") // step * step
    out = minute.groupby("ts", as_index=False).agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"),
        volume=("volume", "sum"), spread=("spread", "mean"))
    return out.assign(buy=np.nan, sell=np.nan)


def pull_day(store, symbol, day, step=300, tf="5m"):
    """Store one UTC day. Returns the number of bars, 0 when the host has none."""
    inst, d = INSTRUMENTS[symbol], pd.Timestamp(day, unit="s")
    sides = [fetch(URL.format(inst.dukascopy, d.year, d.month - 1, d.day, side), 1_000_000) for side in ("BID", "ASK")]
    if not all(sides):
        return 0
    df = bars(*sides, day, inst.duka_scale, step)
    if len(df):
        store.write("dukascopy", symbol, tf, df)
    return len(df)
