import numpy as np
import pandas as pd
import pytest


def bars(closes, start="2024-01-02T00:00:00Z", step=300, spread=0.0, wick=0.0, volume=100.0):
    """Contiguous bars: each opens at the previous close."""
    c = np.asarray(closes, float)
    o = np.concatenate([[c[0]], c[:-1]])
    t0 = int(pd.Timestamp(start).timestamp())
    return pd.DataFrame({
        "ts": t0 + step * np.arange(len(c), dtype="int64"),
        "open": o, "high": np.maximum(o, c) + wick, "low": np.minimum(o, c) - wick, "close": c,
        "volume": np.full(len(c), float(volume)), "spread": np.full(len(c), float(spread)),
        "buy": np.full(len(c), np.nan), "sell": np.full(len(c), np.nan),
    })


@pytest.fixture
def make_bars():
    return bars
