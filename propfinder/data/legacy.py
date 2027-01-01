"""Read-only import of the FTMO bars already stored under data/history."""
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..instruments import INSTRUMENTS


def _hourly_spread(spec, hours, close):
    """Recorded median spread for the hour, as a price. The broker's spread scales with price, so old bars use the
    recording's own points scaled by their price level; the recording covers the most recent ~4 years."""
    rec = spec["recorded_spread_m15"]
    points = np.full(24, float(rec["median_points"]))
    for row in rec["by_utc_hour"]:
        if row["n"] > 0 and row["median"] > 0:
            points[row["h"]] = row["median"]
    reference = np.median(close[-min(len(close), 300_000):])
    return points[hours] * spec["point"] * close / reference


def import_ftmo(store, history, symbol, tf):
    """Copy one series into the store as source `ftmo`. Returns the number of bars read."""
    history = Path(history)
    parts = []
    for path in sorted((history / "ftmo" / f"ohlcv.{symbol}.{tf}").glob("[0-9]*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            parts.append(pd.DataFrame(json.load(fh)["candles"]))
    df = pd.concat(parts, ignore_index=True)
    when = pd.to_datetime(df.pop("time"), utc=True)
    df["ts"] = when.dt.tz_localize(None).astype("datetime64[s]").astype("int64")
    spec_path = history / "costs" / "ftmo" / f"symbolspec.{INSTRUMENTS[symbol].mt5}.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    df["spread"] = _hourly_spread(spec, when.dt.hour.to_numpy(), df.close.to_numpy())
    store.write("ftmo", symbol, tf, df)
    return len(df)
