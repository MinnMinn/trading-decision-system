"""Combines methods that earn at different times. Chosen on discovery and confirmation data only."""
import hashlib

import numpy as np
import pandas as pd

from .data.mt5 import to_server
from .funds import PROGRAMS, challenge

RISKS = (0.0025, 0.005, 0.0075, 0.01)
MAX_MEMBERS = 8
MAX_CORRELATION = 0.3
SHARED_DAYS = 60  # fewer days with trades in common time say nothing about likeness


def best_plan(trades, seed, first=None, last=None):
    """(program, risk, full, half): the plan that survives best when the edge is halved."""
    plans = []
    for name, program in PROGRAMS.items():
        for risk in RISKS:
            half = challenge(trades, program, risk, seed, first, last, edge=0.5)
            plans.append((half.passed - half.failed, name, risk, half))
    _, name, risk, half = max(plans, key=lambda p: p[0])
    return name, risk, challenge(trades, PROGRAMS[name], risk, seed, first, last), half


def _by_day(trades):
    day = to_server(trades.entry_ts.to_numpy()) // 86400
    return pd.Series(trades.r.to_numpy()).groupby(day).sum()


def correlation(a, b):
    """Of the daily results of two lists of trades, over the time they have in common."""
    first, last = (f(g(t.entry_ts) for t in (a, b)) for f, g in ((max, min), (min, max)))
    a, b = (t[t.entry_ts.between(first, last)] for t in (a, b))
    if not len(a) or not len(b):
        return 0.0
    daily = pd.DataFrame({"a": _by_day(a), "b": _by_day(b)}).fillna(0)
    return float(daily.corr().fillna(0).loc["a", "b"]) if len(daily) >= SHARED_DAYS else 0.0


def score(trades):
    """Yearly Sharpe of daily R over calendar weekdays."""
    d = _by_day(trades)
    d = d.reindex(np.arange(d.index.min(), d.index.max() + 1), fill_value=0)
    d = d[((d.index.to_numpy() + 3) % 7 < 5) | (d.to_numpy() != 0)]
    return float(d.mean() / d.std() * np.sqrt(252)) if d.std() > 0 else 0.0


def merge(parts):
    return pd.concat([t.assign(method=k) for k, t in parts.items()]).sort_values(["entry_ts", "method"],
                                                                                ignore_index=True)


def assemble(pool):
    """Greedy: start from the best method, add the one that helps most and is not a copy of a member."""
    daily = pd.DataFrame({k: _by_day(t) for k, t in pool.items()}).fillna(0)
    corr = daily.corr().fillna(0)
    chosen = [max(sorted(pool), key=lambda k: score(pool[k]))]
    best = score(pool[chosen[0]])
    while len(chosen) < MAX_MEMBERS:
        options = [k for k in sorted(pool) if k not in chosen and corr.loc[k, chosen].max() < MAX_CORRELATION]
        if not options:
            break
        scored = {k: score(merge({c: pool[c] for c in [*chosen, k]})) for k in options}
        k = max(options, key=scored.get)
        if scored[k] <= best + 0.05:
            break
        chosen.append(k)
        best = scored[k]
    return sorted(chosen)


def book_id(members):
    return "book-" + hashlib.sha256(",".join(sorted(members)).encode()).hexdigest()[:10]
