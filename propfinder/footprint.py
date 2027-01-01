"""Footprint: traded volume by price level and aggressor inside each bar, reduced to the features methods use.

Only real trades with a known aggressor qualify. Spot forex and CFD feeds have none and are refused.
"""
import numpy as np
import pandas as pd
from numba import njit

from .data.binance import TICK

FOOTPRINT = ["ts", "buy", "sell", "poc", "low_buy", "low_sell", "high_buy", "high_sell", "stack_buy", "stack_sell",
             "trades"]
RATIO = 3.0  # diagonal imbalance: one side trades at least this multiple of the other, one level apart
_MAX_LEVELS = 20_000


class NoAggressor(ValueError):
    """The source does not say who the aggressor was."""


@njit(cache=True)
def _reduce(ts, price, qty, buy, start, step, level):
    rows = np.zeros((len(start) - 1, 11))
    for b in range(len(start) - 1):
        i, j = start[b], start[b + 1]
        base = np.floor(price[i:j].min() / level + 1e-9)
        top = np.floor(price[i:j].max() / level + 1e-9)
        n = min(int(top - base) + 1, _MAX_LEVELS)
        up, down = np.zeros(n), np.zeros(n)
        for k in range(i, j):
            lv = min(int(np.floor(price[k] / level + 1e-9) - base), n - 1)
            if buy[k]:
                up[lv] += qty[k]
            else:
                down[lv] += qty[k]
        edge = max(1, n // 4)
        floor = (up.sum() + down.sum()) / n * 0.5  # ignore imbalances made of crumbs
        run_up = run_down = best_up = best_down = 0
        for lv in range(1, n):
            run_up = run_up + 1 if up[lv] >= floor and up[lv] >= RATIO * down[lv - 1] else 0
            run_down = run_down + 1 if down[lv - 1] >= floor and down[lv - 1] >= RATIO * up[lv] else 0
            best_up, best_down = max(best_up, run_up), max(best_down, run_down)
        r = rows[b]
        r[0] = ts[i] // step * step
        r[1], r[2] = up.sum(), down.sum()
        r[3] = (base + np.argmax(up + down) + 0.5) * level
        r[4], r[5] = up[:edge].sum(), down[:edge].sum()
        r[6], r[7] = up[n - edge:].sum(), down[n - edge:].sum()
        r[8], r[9], r[10] = best_up, best_down, j - i
    return rows


def build(ticks, step, level):
    """One row per bar that traded, in FOOTPRINT columns. Ticks must be in time order."""
    if not len(ticks):
        return pd.DataFrame(columns=FOOTPRINT, dtype=float)
    bar = ticks["ts"] // step
    if (np.diff(bar) < 0).any():
        ticks = ticks[np.argsort(ticks["ts"], kind="stable")]
        bar = ticks["ts"] // step
    start = np.concatenate([[0], np.flatnonzero(np.diff(bar)) + 1, [len(bar)]])
    cols = [np.ascontiguousarray(ticks[k]) for k in ("ts", "price", "qty", "buy")]
    return pd.DataFrame(_reduce(*cols, start, step, float(level)), columns=FOOTPRINT).astype({"ts": "int64"})


def build_stream(chunks, step, level=None):
    """As `build`, over consecutive tick arrays. Without `level`, 2 basis points of the first price is used."""
    out, rest = [], np.empty(0, TICK)
    for chunk in chunks:
        t = np.concatenate([rest, chunk])
        if not len(t):
            continue
        level = level or t["price"][0] * 2e-4
        last = t["ts"][-1] // step
        done = t["ts"] // step < last
        out.append(build(t[done], step, level))
        rest = t[~done]
    out.append(build(rest, step, level or 1.0))
    return pd.concat([o for o in out if len(o)], ignore_index=True)


def for_bars(store, source, symbol, bars, tf="5m"):
    """Footprint rows aligned to `bars`; bars without one stay NaN."""
    if bars.buy.isna().all():
        raise NoAggressor(f"{source} {symbol}: no buy/sell side, a footprint would be invented")
    fp = store.read(source, symbol, tf).set_index("ts")
    return fp.reindex(bars.ts).reset_index()
