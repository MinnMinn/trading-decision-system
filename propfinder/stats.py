"""Describes a list of trades. R is profit in units of the money risked, after costs."""
import math

import numpy as np
import pandas as pd

from .data.mt5 import to_server

_RESAMPLES = 2000


def daily(trades):
    """Sum of R per broker weekday from the first to the last trade, empty days as zero."""
    day = to_server(trades.entry_ts.to_numpy()) // 86400
    span = np.arange(day.min(), day.max() + 1)
    total = np.bincount(day - day.min(), weights=trades.r, minlength=len(span))
    keep = ((span + 3) % 7 < 5) | (total != 0)
    return total[keep]


def t_tail(t, df):
    """Chance of a value above `t` in Student's distribution: a regularised incomplete beta, by continued fraction."""
    if t == 0:
        return 0.5
    a, b, x = df / 2, 0.5, df / (df + t * t)
    swap = x >= (a + 1) / (a + b + 2)  # the fraction converges quickly on one side only
    if swap:
        a, b, x = b, a, t * t / (df + t * t)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x)) / a
    c, d = 1.0, 1 / (1 - (a + b) * x / (a + 1))
    value = d
    for m in range(1, 1000):
        for k in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                  -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d, c = 1 / (1 + k * d), 1 + k / c
            value *= c * d
        if abs(c * d - 1) < 1e-14:
            break
    both = 1 - front * value if swap else front * value
    return both / 2 if t > 0 else 1 - both / 2


def edge_p(trades):
    """One-sided probability of an average this high by luck. Trades of one day count as one observation.

    Two things make luck look better than it is, and both are paid for: few days (Student's distribution) and many
    small wins with a rare big loss (Hall's correction for skewness, applied only when it lowers the result)."""
    day = to_server(trades.entry_ts.to_numpy()) // 86400
    _, group = np.unique(day, return_inverse=True)
    n = group.max() + 1 if len(group) else 0
    if n < 10:
        return 1.0
    centred = np.bincount(group, weights=trades.r - trades.r.mean())
    se = math.sqrt((centred**2).sum() * n / (n - 1)) / len(trades)
    if se == 0:
        return 1.0
    n = int(n)
    skew = min(0.0, (centred**3).mean() / (centred**2).mean() ** 1.5 * ((n - 1) / n) ** 1.5)
    u = trades.r.mean() / se / math.sqrt(n)
    u += skew * u * u / 3 + skew * skew * u**3 / 27 + skew / (6 * n)
    return float(t_tail(u * math.sqrt(n), n - 1))


def _interval(trades, seed):
    """95 % interval of the average R, resampling whole days."""
    day = to_server(trades.entry_ts.to_numpy()) // 86400
    _, group = np.unique(day, return_inverse=True)
    total, count = np.bincount(group, weights=trades.r), np.bincount(group)
    pick = np.random.default_rng(seed).integers(0, len(total), (_RESAMPLES, len(total)))
    means = total[pick].sum(1) / count[pick].sum(1)
    return np.percentile(means, [2.5, 97.5])


def years(trades):
    """[year, trades, sum of R] per calendar year of entry, in UTC."""
    when = pd.to_datetime(trades.entry_ts.to_numpy(), unit="s").year
    g = trades.r.groupby(np.asarray(when))
    return [[int(y), int(n), float(s)] for y, n, s in zip(g.size().index, g.size(), g.sum(), strict=True)]


def metrics(trades, seed):
    if trades.empty:
        return {"trades": 0, "span_days": 0, "p": 1.0}
    r = trades.sort_values("exit_ts").r.to_numpy()
    won, lost = r[r > 0], -r[r <= 0]
    curve = np.concatenate([[0], np.cumsum(r)])
    d = daily(trades)
    low, high = _interval(trades, seed)
    span = (trades.entry_ts.max() - trades.entry_ts.min()) / 86400
    return {
        "trades": len(r), "span_days": float(span), "win_rate": float((r > 0).mean()),
        "rr": float(won.mean() / lost.mean()) if len(won) and lost.sum() > 0 else float("nan"),
        "expectancy": float(r.mean()), "low": float(low), "high": float(high),
        "profit_factor": float(won.sum() / lost.sum()) if lost.sum() > 0 else float("nan"),
        "max_drawdown_r": float((np.maximum.accumulate(curve) - curve).max()),
        "per_week": float(len(r) / max(span / 7, 1 / 7)),
        "sharpe": float(d.mean() / d.std() * math.sqrt(252)) if d.std() > 0 else 0.0, "p": edge_p(trades)}


def curve(trades, points=300):
    """(exit time, cumulative R), thinned for charts."""
    t = trades.sort_values("exit_ts")
    total = t.r.cumsum()
    keep = np.unique(np.linspace(0, len(t) - 1, min(points, len(t))).astype(int)) if len(t) else []
    return pd.DataFrame({"ts": t.exit_ts.to_numpy()[keep], "r": total.to_numpy()[keep]})
