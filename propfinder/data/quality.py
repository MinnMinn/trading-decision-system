"""Defects in a bar series are named, never repaired: no bar is invented to fill a gap."""
from typing import NamedTuple

import numpy as np


class Issue(NamedTuple):
    kind: str  # missing | duplicate | out_of_order | future | invalid
    ts: int  # first affected bar
    count: int


def _invalid(df):
    o, h, lo, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    finite = np.isfinite(o) & np.isfinite(h) & np.isfinite(lo) & np.isfinite(c)
    return ~(finite & (lo > 0) & (h >= np.maximum(o, c)) & (lo <= np.minimum(o, c)))


def _is_weekend(start, end):
    """A gap inside Friday 20:00 to Monday 00:00 UTC, when spot and CFD markets are shut."""
    days = (start // 86400 + 3) % 7  # Monday is 0
    friday = start // 86400 * 86400 - (days - 4) * 86400
    return start >= friday + 20 * 3600 and end <= friday + 72 * 3600


def audit(df, step, now, continuous=False):
    """Every defect in the series, in kind order. `continuous` markets have no weekend."""
    ts = df.ts.to_numpy()
    found = []

    def add(kind, mask):
        if mask.any():
            found.append(Issue(kind, int(ts[mask][0]), int(mask.sum())))

    add("duplicate", df.ts.duplicated().to_numpy())
    add("out_of_order", np.concatenate([[False], np.diff(ts) < 0]))
    add("future", ts + step > now)
    add("invalid", _invalid(df))
    uniq = np.unique(ts)
    for i in np.flatnonzero(np.diff(uniq) > step):
        first, after = int(uniq[i]) + step, int(uniq[i + 1])
        if continuous or not _is_weekend(first, after):
            found.append(Issue("missing", first, (after - first) // step))
    return found


def usable(df, step, now):
    """The bars a decision at `now` may rest on: closed, valid, unique, in order. Gaps stay gaps."""
    keep = df[(df.ts + step <= now) & ~_invalid(df)]
    return keep.drop_duplicates("ts", keep="last").sort_values("ts").reset_index(drop=True)


_METALS_CLEAN = 1_633_046_400  # 2021-10-01


def drop_phantom_closes(df, kind):
    """Remove the bar before each daily break from the broker's old metal history.

    Until autumn 2021 that bar shows a fall of up to 15 % that the next bar undoes; any reversal method earns a
    fortune on it. The rule looks at the clock only, never at the price, so it cannot favour an outcome."""
    if kind != "metal":
        return df
    ts = df.ts.to_numpy()
    last = np.append(np.diff(ts) > 1800, False) & (ts < _METALS_CLEAN)
    return df[~last].reset_index(drop=True)


def dense_start(df, step):
    """First bar after which every 30-day block holds at least a quarter of a five-day week's bars, or None.

    Some brokers pad years of daily candles into an intraday file; testing on those would be meaningless."""
    ts = df.ts.to_numpy()
    block = ts // (30 * 86400)
    ids, first, count = np.unique(block, return_index=True, return_counts=True)
    enough = count >= 0.25 * (30 * 86400 / step) * 5 / 7
    enough[-1] = True  # the running block is still filling
    enough[1:-1] |= enough[:-2] & enough[2:]  # a single thin month is a gap, not padding
    sparse = np.flatnonzero(~enough)
    i = sparse[-1] + 1 if len(sparse) else 0
    if i >= len(ids) - 1 and not count[-1] >= 0.25 * (30 * 86400 / step) * 5 / 7:
        return None
    # A block may begin with leftover sparse bars: start at the first bar whose 200th successor is near.
    j = int(first[i])
    span = 200 * step * 5
    while j + 200 < len(ts) and ts[j + 200] - ts[j] > span:
        j += 1
    wide = np.flatnonzero(np.diff(ts[j:j + 200]) >= 20 * 3600)
    return int(ts[j + wide[-1] + 1] if len(wide) else ts[j])
