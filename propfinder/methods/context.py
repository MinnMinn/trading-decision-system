"""What a signal block may see: closed bars of its timeframe and helpers that only ever look backwards."""
from functools import cached_property
from typing import NamedTuple

import numpy as np
import pandas as pd
from numba import njit
from numpy.lib.stride_tricks import sliding_window_view

from ..data.mt5 import to_server
from ..data.store import STEP
from ..instruments import PAIRS

_BASE = 300


class NoPair(ValueError):
    """The symbol has no partner to compare with."""


class Signal(NamedTuple):
    """Per bar: direction, the price that proves the idea wrong, and optionally a resting entry and a natural target."""
    side: np.ndarray
    invalid: np.ndarray
    limit: np.ndarray
    target: np.ndarray
    valid: int = 1


def signal(up, down, invalid_up, invalid_down, limit_up=None, limit_down=None, target_up=None, target_down=None,
           valid=1):
    """Combine both directions. A bar that qualifies both ways says nothing."""
    up, down = np.asarray(up, bool), np.asarray(down, bool)
    side = np.where(up & ~down, 1, np.where(down & ~up, -1, 0))

    def choose(a, b):
        if a is None:
            return np.full(len(side), np.nan)
        return np.where(side > 0, a, np.where(side < 0, b, np.nan)).astype(float)

    return Signal(side, choose(invalid_up, invalid_down), choose(limit_up, limit_down),
                  choose(target_up, target_down), valid)


def shift(x, n=1):
    """The value n bars earlier."""
    out = np.full(len(x), np.nan)
    if n < len(x):
        out[n:] = x[:-n] if n else x
    return out


def _window(x, n, f):
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = f(sliding_window_view(np.asarray(x, float), n), axis=1)
    return out


def highest(x, n):
    return pd.Series(x).rolling(n).max().to_numpy()


def lowest(x, n):
    return pd.Series(x).rolling(n).min().to_numpy()


def mean(x, n):
    return _window(x, n, np.mean)


def std(x, n):
    return _window(x, n, np.std)


def rank(x, n):
    """Share of the last n values that are at or below the current one."""
    return pd.Series(x).rolling(n).rank(pct=True).to_numpy()


@njit
def ema(x, n):
    out, a = np.empty(len(x)), 2.0 / (n + 1)
    acc = x[0] if len(x) else 0.0
    for i in range(len(x)):
        acc += a * (x[i] - acc)
        out[i] = acc if i >= n else np.nan
    return out


@njit
def since(mask):
    """Bars since the mask was last true; a large number when it never was."""
    out, last = np.empty(len(mask), np.int64), -10**6
    for i in range(len(mask)):
        if mask[i]:
            last = i
        out[i] = i - last
    return out


@njit
def held(mask, x):
    """x at the last bar where the mask was true."""
    out, value = np.empty(len(x)), np.nan
    for i in range(len(x)):
        if mask[i]:
            value = x[i]
        out[i] = value
    return out


def resample(bars, tf):
    """Bars of `tf` in the broker's day, each with `last`: the index of its final 5-minute bar."""
    step = STEP[tf]
    wall = to_server(bars.ts.to_numpy())
    key = wall // step
    first = np.concatenate([[0], np.flatnonzero(np.diff(key)) + 1])
    last = np.concatenate([first[1:] - 1, [len(bars) - 1]])
    col = {c: bars[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close", "volume", "spread", "buy", "sell")}
    out = {"ts": bars.ts.to_numpy()[first], "wall": key[first] * step, "last": last, "open": col["open"][first],
           "high": np.maximum.reduceat(col["high"], first), "low": np.minimum.reduceat(col["low"], first),
           "close": col["close"][last]}
    for c in ("volume", "buy", "sell"):
        out[c] = np.add.reduceat(col[c], first)
    # The newest group may still be filling; it is a bar only once its last 5 minutes have closed.
    complete = wall[last] + _BASE >= out["wall"] + step
    complete[:-1] = True
    return pd.DataFrame(out)[complete].reset_index(drop=True)


def partner(symbol, bars_of):
    """What a Context needs to read the partner of `symbol`, loaded only when a block asks. None when it has none."""
    if symbol not in PAIRS:
        return None
    other, sign = PAIRS[symbol]
    return lambda: (bars_of(other), sign)


class Context:
    """One symbol on one timeframe."""

    def __init__(self, bars, tf, footprint=None, pair=None):
        self.bars, self.tf, self.step = bars, tf, STEP[tf]
        self.footprint = footprint  # rows aligned to `bars`
        self.pair = pair  # from `partner`
        f = resample(bars, tf)
        self.frame, self.last = f, f["last"].to_numpy()
        self.o, self.h, self.l, self.c, self.v = (f[k].to_numpy() for k in ("open", "high", "low", "close", "volume"))
        self.buy, self.sell, self.wall = f.buy.to_numpy(), f.sell.to_numpy(), f.wall.to_numpy()
        self.day = self.wall // 86400
        self._higher, self._memo = {}, {}

    def __len__(self):
        return len(self.c)

    @cached_property
    def true_range(self):
        before = shift(self.c)
        before[:1] = self.o[:1]
        return np.maximum(self.h, before) - np.minimum(self.l, before)

    @cached_property
    def atr(self):
        return mean(self.true_range, 14)

    @cached_property
    def pair_range(self):
        """(high, low) of the partner in each bar, upside down when it moves opposite. NaN unless the partner's price at
        the bar's very end is there, so live and history agree on what was known."""
        if self.pair is None:
            raise NoPair("no partner to compare with")
        bars, sign = self.pair()
        high, low = np.full(len(self), np.nan), np.full(len(self), np.nan)
        if len(bars):
            f = resample(bars, self.tf)
            wall = f.wall.to_numpy()
            whole = to_server(bars.ts.to_numpy())[f["last"].to_numpy()] + _BASE >= wall + self.step
            _, mine, its = np.intersect1d(self.wall, wall[whole], return_indices=True)
            h, lo = f.high.to_numpy()[whole][its], f.low.to_numpy()[whole][its]
            high[mine], low[mine] = (h, lo) if sign > 0 else (-lo, -h)
        return high, low

    @cached_property
    def minute(self):
        """New York minute of the day at which the bar closes."""
        return ((self.wall - 7 * 3600 + self.step) % 86400) // 60

    def higher(self, tf):
        """(context of the larger timeframe, index of its last bar closed by each bar's close; -1 if none)."""
        if tf not in self._higher:
            big = Context(self.bars, tf)
            self._higher[tf] = big, np.searchsorted(big.wall + big.step, self.wall + self.step, side="right") - 1
        return self._higher[tf]

    def from_higher(self, tf, f):
        """f(larger context), read at each bar's close."""
        big, at = self.higher(tf)
        values = np.append(np.asarray(f(big), float), np.nan)
        return values[at]

    @cached_property
    def _day_start(self):
        return np.concatenate([[True], np.diff(self.day) != 0])

    def day_so_far(self, x, f):
        """Running np.maximum/np.minimum/np.add over the broker day, including this bar."""
        group = np.cumsum(self._day_start)
        s = pd.Series(x).groupby(group)
        return {np.maximum: s.cummax, np.minimum: s.cummin, np.add: s.cumsum}[f]().to_numpy()

    def window(self, start, end):
        """(inside, high, low, done) of a New York clock window [start, end) minutes, per broker day.

        High and low are those of the most recent finished window of the same broker day, else NaN."""
        key = ("window", start, end)
        if key not in self._memo:
            opened = (self.minute - self.step // 60) % 1440
            inside = (opened >= start) & (opened < end) if start < end else (opened >= start) | (opened < end)
            self._memo[key] = (inside, *_window_range(self.day, inside, self.h, self.l))
        return self._memo[key]

    def fp(self, name):
        """A footprint column summed over each bar (stacks take the largest)."""
        if self.footprint is None:
            from ..footprint import NoAggressor
            raise NoAggressor("no footprint was loaded for this symbol")
        x = self.footprint[name].to_numpy(dtype=float)
        first = np.concatenate([[0], self.last[:-1] + 1]) if len(self.last) else np.empty(0, int)
        op = np.fmax if name.startswith("stack") else np.add
        return op.reduceat(x[: self.last[-1] + 1], first)


@njit
def _window_range(day, inside, h, lo):
    n = len(day)
    hi, low = np.full(n, np.nan), np.full(n, np.nan)
    run_h = run_l = done_h = done_l = np.nan
    for i in range(n):
        if i == 0 or day[i] != day[i - 1]:
            run_h = run_l = done_h = done_l = np.nan
        if inside[i]:
            run_h = h[i] if np.isnan(run_h) else max(run_h, h[i])
            run_l = lo[i] if np.isnan(run_l) else min(run_l, lo[i])
        elif not np.isnan(run_h):
            done_h, done_l = run_h, run_l
        hi[i], low[i] = done_h, done_l
    return hi, low
