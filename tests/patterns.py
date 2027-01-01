"""Hand-drawn bars for signal tests."""
import numpy as np
import pandas as pd

from propfinder.footprint import FOOTPRINT
from propfinder.methods.context import Context


def walk(n, seed=0, step=0.001, start="2024-01-02T22:00Z", fp=True):
    """A random walk with volume, a taker side and a footprint."""
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, step, n) * np.exp(rng.normal(0, 0.5, n))))
    o = np.concatenate([[100], c[:-1]])
    buy, sell = rng.exponential(50, n), rng.exponential(50, n)
    bars = pd.DataFrame({
        "ts": int(pd.Timestamp(start).timestamp()) + 300 * np.arange(n), "open": o,
        "high": np.maximum(o, c) * (1 + rng.exponential(step / 2, n)),
        "low": np.minimum(o, c) * (1 - rng.exponential(step / 2, n)), "close": c,
        "volume": buy + sell, "spread": 0.001, "buy": buy, "sell": sell})
    return bars, footprint(bars, rng) if fp else None


def footprint(bars, rng=None, **given):
    n = len(bars)
    f = pd.DataFrame({k: np.zeros(n) for k in FOOTPRINT})
    f["ts"], f["buy"], f["sell"] = bars.ts, bars.buy, bars.sell
    if rng is not None:
        f["poc"] = bars.low + (bars.high - bars.low) * rng.random(n)
        for side in ("buy", "sell"):
            f[f"low_{side}"], f[f"high_{side}"] = bars[side] * rng.random(n) * 0.6, bars[side] * rng.random(n) * 0.6
            f[f"stack_{side}"] = rng.integers(0, 6, n)
        f["trades"] = 10
    for name, value in given.items():
        f[name] = value
    return f


def companion(bars, seed=7, sign=1):
    """A partner symbol that mostly moves along: the same prices plus its own small noise."""
    rng = np.random.default_rng(seed)
    noise = np.exp(rng.normal(0, 0.0004, len(bars)))
    pair = bars.copy()
    for k in ("open", "high", "low", "close"):
        pair[k] = bars[k] * noise
    return lambda: (pair, sign)


def drawn(rows, quiet=60, start="2024-01-03T14:00Z", volume=100.0, fp=None, level=100.0, wiggle=0.5, pair=None):
    """`quiet` small bars around `level`, then `rows` of (open, high, low, close[, volume[, buy share]])."""
    side = np.where(np.arange(quiet) % 2 == 0, 1, -1)
    o = level - side * wiggle / 2
    c = level + side * wiggle / 2
    body = np.column_stack([o, np.maximum(o, c) + wiggle / 2, np.minimum(o, c) - wiggle / 2, c,
                            np.full(quiet, volume), np.full(quiet, 0.5)])
    extra = np.array([[*r, *([volume, 0.5][len(r) - 4:])] for r in rows], float)
    a = np.vstack([body, extra])
    bars = pd.DataFrame(a[:, :5], columns=["open", "high", "low", "close", "volume"])
    bars["ts"] = int(pd.Timestamp(start).timestamp()) + 300 * np.arange(len(a))
    bars["spread"] = 0.0
    bars["buy"], bars["sell"] = bars.volume * a[:, 5], bars.volume * (1 - a[:, 5])
    return Context(bars, "5m", None if fp is None else footprint(bars, **fp(bars)),
                   None if pair is None else lambda: (pair.bars, 1))


def mirrored(rows, level=100.0):
    """The same picture upside down."""
    return [(2 * level - r[0], 2 * level - r[2], 2 * level - r[1], 2 * level - r[3], *r[4:5],
             *(1 - x for x in r[5:6])) for r in rows]
