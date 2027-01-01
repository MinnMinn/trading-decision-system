"""Prop-firm challenges, played trade by trade on resampled days.

Source of the rules: the table in docs/specs/prop-method-search/spec.md. Where sources disagreed the stricter reading
is used. Touching a loss limit counts as breaking it. Loss on open positions counts: every open trade is assumed to
be at its worst at the same moment.
"""
from typing import NamedTuple

import numpy as np
from numba import njit

from .data.mt5 import to_server

OWN_BRAKE = 0.025  # no new trade on a day that has lost this much
MAX_OPEN = 0.02
MAX_DAYS = 750
SIMS = 2000
BLOCK = 5  # consecutive days drawn together, so that streaks survive the resampling


class Program(NamedTuple):
    title: str
    firm: str
    targets: tuple  # one profit target per phase
    daily: float  # 0 when there is no daily rule
    total: float
    trailing: bool = False  # the floor follows the best end-of-day balance
    pause: bool = False  # touching the daily limit ends the day instead of the challenge
    min_days: int = 0
    profit_days: int = 0  # days that each earn at least 0.5 %
    best_day: float = 0.0  # largest share of the profit one day may hold


PROGRAMS = {
    "ftmo_2step": Program("FTMO 2 bước", "FTMO", (0.10, 0.05), 0.05, 0.10, min_days=4),
    "ftmo_1step": Program("FTMO 1 bước", "FTMO", (0.10,), 0.03, 0.10, trailing=True, best_day=0.5),
    "5ers_high_stakes": Program("The5ers High Stakes", "The5ers", (0.10, 0.05), 0.04, 0.10, profit_days=3),
    "5ers_hyper_growth": Program("The5ers Hyper Growth", "The5ers", (0.10,), 0.03, 0.06, pause=True),
    "5ers_pro_growth": Program("The5ers Pro Growth", "The5ers", (0.10,), 0.03, 0.06, profit_days=3),
    "5ers_bootcamp": Program("The5ers Bootcamp", "The5ers", (0.06, 0.06, 0.06), 0.0, 0.05),
}


class Days(NamedTuple):
    """Entry and exit events in time order, sliced by day: start[d]:start[d + 1]."""
    start: np.ndarray
    trade: np.ndarray
    opening: np.ndarray
    r: np.ndarray
    mae: np.ndarray

    @classmethod
    def of(cls, trades, count):
        """`trades` has day (0..count-1), entry_ts, exit_ts, r, mae. An exit belongs to the day of its entry."""
        n = len(trades)
        day = np.tile(trades.day.to_numpy(), 2)
        when = np.concatenate([trades.entry_ts, trades.exit_ts])
        opening = np.repeat([True, False], n)
        trade = np.tile(np.arange(n), 2)
        # At the same instant an old position closes before a new one opens, but never before it opened itself.
        same_bar = np.tile((trades.entry_ts == trades.exit_ts).to_numpy(), 2) & ~opening
        order = np.lexsort((trade, np.where(same_bar, 2, opening), when, day))
        start = np.searchsorted(day[order], np.arange(count + 1))
        return cls(start, trade[order], opening[order], trades.r.to_numpy(dtype=float),
                   np.maximum(trades.mae.to_numpy(dtype=float), 0))


_E = 1e-9


@njit(cache=True)
def _play(start, trade, opening, r, mae, sequence, risk, brake, max_open, targets, daily, total, trailing, pause,
          min_days, profit_days, best_day):
    """(1 pass, -1 fail, 0 still open; days used)."""
    taken = np.zeros(len(r), np.bool_)
    used = 0
    balance, top = 1.0, 1.0
    phase, traded, winners, largest = 0, 0, 0, 0.0
    for d in sequence:
        used += 1
        day_start = balance
        floor = (top if trailing else 1.0) - total
        floating, count, over, active, reached = 0.0, 0, False, False, False
        for e in range(start[d], start[d + 1]):
            t = trade[e]
            if opening[e]:
                taken[t] = not over and (count + 1) * risk <= max_open + _E and day_start - balance < brake - _E
                if not taken[t]:
                    continue
                active = True
                count += 1
                floating += mae[t] * risk
                low = balance - floating
                if low <= floor + _E:
                    return -1, used
                if daily > 0 and day_start - low >= daily - _E:
                    if not pause:
                        return -1, used
                    # The firm closes everything at the limit and the day is over.
                    balance = day_start - daily
                    over, floating, count = True, 0.0, 0
                    break
            elif taken[t]:
                taken[t] = False
                count -= 1
                floating -= mae[t] * risk
                balance += r[t] * risk
                low = balance - floating
                if low <= floor + _E:
                    return -1, used
                if daily > 0 and day_start - low >= daily - _E:
                    if not pause:
                        return -1, used
                    balance = day_start - daily
                    over = True
                    break
                reached = balance >= 1.0 + targets[phase] - _E and count == 0
                if reached:
                    largest_now = max(largest, balance - day_start)
                    ok_days = winners + (1 if balance - day_start >= 0.005 - _E else 0) >= profit_days
                    if ok_days and (best_day == 0 or largest_now <= best_day * (balance - 1.0) + _E):
                        break  # nothing is gained by trading on
        for e in range(start[d], start[d + 1]):
            taken[trade[e]] = False
        gain = balance - day_start
        traded += 1 if active else 0
        winners += 1 if gain >= 0.005 - _E else 0
        largest = max(largest, gain)
        top = max(top, balance)
        if balance >= 1.0 + targets[phase] - _E and winners >= profit_days and (
                best_day == 0 or largest <= best_day * (balance - 1.0) + _E):
            used += max(0, min_days - traded)  # remaining required days are filled with token trades
            phase += 1
            if phase == len(targets):
                return 1, used
            balance, top, traded, winners, largest = 1.0, 1.0, 0, 0, 0.0
    return 0, used


@njit(cache=True)
def _many(seed, sims, block, length, count, start, trade, opening, r, mae, risk, brake, max_open, targets, daily,
          total, trailing, pause, min_days, profit_days, best_day):
    np.random.seed(seed)
    status, used = np.empty(sims, np.int64), np.empty(sims, np.int64)
    sequence = np.empty(length, np.int64)
    for s in range(sims):
        for i in range(0, length, block):
            first = np.random.randint(0, count)
            for k in range(min(block, length - i)):
                sequence[i + k] = (first + k) % count
        status[s], used[s] = _play(start, trade, opening, r, mae, sequence, risk, brake, max_open, targets, daily,
                                   total, trailing, pause, min_days, profit_days, best_day)
    return status, used


def _rules(p):
    return (np.array(p.targets), p.daily, p.total, p.trailing, p.pause, p.min_days, p.profit_days, p.best_day)


def play(program, days, sequence, risk, brake=OWN_BRAKE):
    """One attempt over the given order of days: (pass | fail | open, trading days used)."""
    status, used = _play(*days, sequence, risk, brake, MAX_OPEN, *_rules(program))
    return {1: "pass", -1: "fail", 0: "open"}[status], used


class Chance(NamedTuple):
    passed: float
    failed: float
    median_days: float  # of the attempts that passed; NaN when none did


def by_day(trades, first=None, last=None):
    """Trades on a weekday calendar that keeps the days without trades. Returns Days."""
    day = to_server(trades.entry_ts.to_numpy()) // 86400
    low = day.min() if first is None else to_server(np.array([first]))[0] // 86400
    high = day.max() if last is None else to_server(np.array([last]))[0] // 86400
    span = np.arange(low, high + 1)
    weekday = (span + 3) % 7 < 5
    position = np.cumsum(weekday) - 1  # a weekend trade (coins) joins the Friday before it
    return Days.of(trades.assign(day=np.maximum(position[day - low], 0)), int(weekday.sum()))


def challenge(trades, program, risk, seed, first=None, last=None, edge=1.0):
    """Chance of each outcome when days are redrawn in blocks. `edge` 0.5 halves the average trade."""
    if edge != 1.0:
        trades = trades.assign(r=trades.r - (1 - edge) * trades.r.mean())
    days = by_day(trades, first, last)
    status, used = _many(seed % 2**32, SIMS, BLOCK, MAX_DAYS, len(days.start) - 1, *days, risk, OWN_BRAKE, MAX_OPEN,
                         *_rules(program))
    won = status == 1
    return Chance(float(won.mean()), float((status == -1).mean()),
                  float(np.median(used[won])) if won.any() else float("nan"))
