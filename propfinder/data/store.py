"""Bars on disk: one .npy record array per source, symbol, timeframe and UTC year. Times are bar-open epoch seconds."""
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from ..files import replace

COLUMNS = ["ts", "open", "high", "low", "close", "volume", "spread", "buy", "sell"]
STEP = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400, "1d": 86400}
_OLDEST = 946_684_800  # 2000-01-01


class BadTime(ValueError):
    """A bar carries a time no bar can have."""


def frame(df, columns=COLUMNS):
    """Conform to `columns`. `spread` is in price units; `buy`/`sell` are aggressor volumes, NaN where unknown."""
    out = df.reindex(columns=columns).astype({c: "float64" for c in columns[1:]})
    return out.astype({"ts": "int64"})


def load_array(path):
    return pd.DataFrame(np.load(path, allow_pickle=False))


def save_array(path, df):
    """Atomic: a reader sees the old file or the new one, never half of either."""
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
    with open(tmp, "wb") as fh:
        np.save(fh, df.to_records(index=False), allow_pickle=False)
    replace(tmp, path)


class Store:
    def __init__(self, root, columns=COLUMNS):
        self.root, self.columns = Path(root), columns
        self.base = self.root / ("bars" if columns is COLUMNS else "footprints")

    def folder(self, source, symbol, tf):
        return self.base / source / symbol / tf

    def write(self, source, symbol, tf, df):
        """Merge by time; a later write of the same bar wins, so repeating an import changes nothing."""
        df = frame(df, self.columns)
        ts = df.ts.to_numpy()
        wrong = (ts < _OLDEST) | (ts > time.time() + 86400) | (ts % STEP[tf] != 0)
        if wrong.any():
            raise BadTime(f"{source} {symbol} {tf}: {int(wrong.sum())} bars with an impossible time")
        folder = self.folder(source, symbol, tf)
        folder.mkdir(parents=True, exist_ok=True)
        years = df.ts.to_numpy().astype("datetime64[s]").astype("datetime64[Y]").astype(int) + 1970
        for year in np.unique(years):
            path = folder / f"{year}.npy"
            part = df[years == year]
            if path.exists():
                part = pd.concat([load_array(path), part])
            part = part.drop_duplicates("ts", keep="last").sort_values("ts")
            save_array(path, part)

    def read(self, source, symbol, tf, start=None, end=None):
        """Bars opening in [start, end), epoch seconds."""
        files = sorted(self.folder(source, symbol, tf).glob("*.npy"))
        if not files:
            raise FileNotFoundError(f"no {tf} bars for {symbol} from {source}")
        df = pd.concat([load_array(f) for f in files], ignore_index=True)
        if start is not None:
            df = df[df.ts >= start]
        if end is not None:
            df = df[df.ts < end]
        return df.reset_index(drop=True)

    def symbols(self, source):
        base = self.base / source
        return sorted({p.parents[1].name for p in base.glob("*/*/*.npy")})
