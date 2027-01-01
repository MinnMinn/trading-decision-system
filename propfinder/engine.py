"""Turns orders into trades on 5-minute bid bars, one position at a time, always taking the worse reading of a bar.

An order is decided at the close of its bar and can fill from the next bar on. Longs buy at the ask and sell at the
bid, shorts the reverse. A bar that touches stop and target counts as the stop.
"""
from typing import NamedTuple

import numpy as np
import pandas as pd
from numba import njit

from .data.mt5 import to_server

STEP = 300
MIN_STOP_SPREADS = 5.0
FLAT_MINUTE = 23 * 60 + 45  # broker day; intraday positions are closed 15 minutes before it ends, or at
# the next day's first price where the market closes earlier
REASONS = np.array(["stop", "target", "time", "end"])
NEVER = 10**9


class Rules(NamedTuple):
    intraday: bool = True
    max_hold: int = NEVER  # bars
    breakeven: float = 0.0  # move the stop to entry after this many R; 0 is off
    trail: float = 0.0  # keep the stop this many R behind the best price; 0 is off


class Orders(NamedTuple):
    side: np.ndarray  # 1, -1, 0
    stop: np.ndarray
    target: np.ndarray  # price, or NaN to use rr
    rr: np.ndarray
    limit: np.ndarray  # NaN is a market order
    valid: np.ndarray  # bars a limit order stays

    @classmethod
    def empty(cls, n):
        nan = [np.full(n, np.nan) for _ in range(4)]
        return cls(np.zeros(n, "int64"), *nan, np.ones(n, "int64"))


def calendar(ts, triple):
    """(may not hold intraday here, swap nights charged on arriving at this bar)."""
    wall = to_server(ts)
    day = wall // 86400
    flat = (wall % 86400 // 60 >= FLAT_MINUTE) | (np.diff(day, prepend=day[0]) > 0)
    first = int(day[0])
    span = np.arange(first, int(day[-1]) + 1)
    weekday = (span + 3) % 7
    charge = np.where(weekday >= 5, 0, np.where(weekday == triple, 3, 1))
    total = np.concatenate([[0], np.cumsum(charge)])
    return flat, np.diff(total[day - first], prepend=total[0])


@njit
def _run(ts, op, hi, lo, cl, sp, side, stop_, target_, rr, limit, valid, flat, nights,
         commission, slip, swap_long, swap_short, intraday, max_hold, breakeven, trail):
    n = len(ts)
    out = np.empty((n, 9))
    count, i = 0, 0
    while i < n - 1:
        s = side[i]
        if s == 0:
            i += 1
            continue
        j, price = -1, 0.0
        market = np.isnan(limit[i])
        if market:
            k = i + 1
            if ts[k] - ts[i] <= 2 * STEP and not (intraday and flat[k]):
                j, price = k, op[k] + (sp[k] if s > 0 else 0.0) + s * slip * sp[k]
        else:
            for k in range(i + 1, min(i + 1 + valid[i], n)):
                if (intraday and flat[k]) or (k - 1 > i and side[k - 1] != 0):
                    break  # a newer signal replaces the resting order the moment it appears
                if s > 0 and lo[k] + sp[k] < limit[i]:
                    j, price = k, min(limit[i], op[k] + sp[k])
                    break
                if s < 0 and hi[k] > limit[i]:
                    j, price = k, max(limit[i], op[k])
                    break
        if j < 0:
            i += 1
            continue
        stop = stop_[i]
        risk = s * (price - stop)
        target = price + s * rr[i] * risk if np.isnan(target_[i]) else target_[i]
        if not (risk > 0 and risk >= MIN_STOP_SPREADS * sp[j] and s * (target - price) > 0):
            i += 1
            continue
        best, worst, held, reason, done = price, 0.0, 0.0, 3, n - 1
        exit_ = cl[n - 1] + (0.0 if s > 0 else sp[n - 1])
        for k in range(j, n):
            ask = 0.0 if s > 0 else sp[k]
            first, high, low = op[k] + ask, hi[k] + ask, lo[k] + ask
            against, along = (low, high) if s > 0 else (high, low)
            if k > j:
                held += nights[k]
                if (intraday and flat[k]) or k - j >= max_hold:
                    exit_, reason, done = first - s * slip * sp[k], 2, k
                    worst = max(worst, s * (price - first))
                    break
            if s * (against - stop) <= 0:
                level = first if k > j and s * (first - stop) < 0 else stop
                exit_, reason, done = level - s * slip * sp[k], 0, k
                worst = max(worst, s * (price - level))
                break
            worst = max(worst, s * (price - against))
            if (k > j or market) and s * (along - target) >= 0:
                exit_, reason, done = target, 1, k
                break
            if k > j or market:
                best = max(best, along) if s > 0 else min(best, along)
            if breakeven > 0 and s * (best - price) >= breakeven * risk:
                stop = max(stop, price) if s > 0 else min(stop, price)
            if trail > 0:
                moved = best - s * trail * risk
                stop = max(stop, moved) if s > 0 else min(stop, moved)
        gain = s * (exit_ - price) - commission * price + held * (swap_long if s > 0 else swap_short) * price
        row = out[count]
        row[0], row[1], row[2], row[3], row[4] = i, j, done, s, price
        row[5], row[6], row[7], row[8] = exit_, gain / risk, worst / risk, reason
        count += 1
        i = done
    return out[:count]


def simulate(bars, orders, costs, rules):
    """One row per trade; r is net of every cost, in units of the money risked."""
    flat, nights = calendar(bars.ts.to_numpy(), costs.triple)
    price = [bars[c].to_numpy(dtype="float64") for c in ("open", "high", "low", "close", "spread")]
    raw = _run(bars.ts.to_numpy(), *price, *orders, flat, nights.astype("float64"), costs.commission, costs.slip,
               costs.swap_long, costs.swap_short, *rules)
    signal, entry, done = (raw[:, k].astype("int64") for k in range(3))
    ts = bars.ts.to_numpy()
    return pd.DataFrame({
        "signal_i": signal, "entry_i": entry, "exit_i": done, "entry_ts": ts[entry], "exit_ts": ts[done],
        "side": raw[:, 3].astype("int64"), "entry": raw[:, 4], "stop": orders.stop[signal], "exit": raw[:, 5],
        "r": raw[:, 6], "mae": raw[:, 7], "reason": REASONS[raw[:, 8].astype("int64")]})
