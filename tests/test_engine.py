import numpy as np
import pandas as pd
import pytest
import reference_engine as ref

from propfinder.costs import Costs, for_symbol
from propfinder.engine import Orders, Rules, simulate

FREE = Costs(commission=0.0, slip=0.0, swap_long=0.0, swap_short=0.0, triple=2)


def one(n, i, side, stop, target=np.nan, rr=np.nan, limit=np.nan, valid=1):
    o = Orders.empty(n)
    o.side[i], o.stop[i], o.target[i], o.rr[i], o.limit[i], o.valid[i] = side, stop, target, rr, limit, valid
    return o


def test_pms_10_engine_parity_on_random_prices():
    rng = np.random.default_rng(7)
    compared = 0
    for case in range(1000):
        n = 400
        c = 100 + np.cumsum(rng.normal(0, 0.05, n))
        o = np.concatenate([[c[0]], c[:-1]]) + rng.normal(0, 0.01, n)
        # Random start across the year covers clock changes, weekends and the three-night rollover.
        ts = 1_704_067_200 + int(rng.integers(0, 365 * 288)) * 300 + 300 * np.cumsum(rng.choice([1, 1, 1, 1, 9], n))
        bars = pd.DataFrame({"ts": ts, "open": o, "high": np.maximum(o, c) + rng.exponential(0.02, n),
                             "low": np.minimum(o, c) - rng.exponential(0.02, n), "close": c,
                             "spread": rng.uniform(0, 0.02, n)})
        cost = Costs(commission=2e-5, slip=0.25, swap_long=-3e-5, swap_short=1e-5, triple=2)
        rules = Rules(intraday=bool(case % 2), max_hold=int(rng.integers(5, 200)),
                      breakeven=float(rng.choice([0, 1.0])), trail=float(rng.choice([0, 1.5])))
        orders, plain = Orders.empty(n), {}
        for i in range(3, n - 1, 11):
            side = int(rng.choice([-1, 1]))
            stop = c[i] - side * rng.uniform(0.02, 0.4)
            use_rr, use_limit = rng.random() < 0.5, rng.random() < 0.4
            target = np.nan if use_rr else c[i] + side * rng.uniform(0.05, 0.6)
            rr = rng.uniform(0.5, 3) if use_rr else np.nan
            limit = c[i] - side * rng.uniform(0, 0.02) if use_limit else np.nan
            valid = int(rng.integers(1, 12))
            orders.side[i], orders.stop[i], orders.target[i] = side, stop, target
            orders.rr[i], orders.limit[i], orders.valid[i] = rr, limit, valid
            plain[i] = {"side": side, "stop": stop, "target": None if use_rr else target, "rr": rr,
                        "limit": limit if use_limit else None, "valid": valid}
        got = simulate(bars, orders, cost, rules)
        want = ref.trades(bars.to_dict("records"), plain, cost._asdict(), rules.intraday, rules.max_hold,
                          rules.breakeven, rules.trail)
        assert got.entry_i.tolist() == [t["entry_i"] for t in want], case
        assert got.exit_i.tolist() == [t["exit_i"] for t in want], case
        assert got.reason.tolist() == [t["why"] for t in want], case
        assert got.r.to_numpy() == pytest.approx([t["r"] for t in want], abs=1e-9), case
        assert got.mae.to_numpy() == pytest.approx([t["mae"] for t in want], abs=1e-9), case
        compared += len(want)
    assert compared > 5000


def test_pms_10_engine_parity_stop_wins_when_both_are_touched(make_bars):
    bars = make_bars([100, 100, 100], wick=2.0)
    got = simulate(bars, one(3, 0, 1, stop=99.0, target=101.0), FREE, Rules())
    assert got.reason.tolist() == ["stop"]
    assert got.r[0] == pytest.approx(-1.0)


def test_pms_10_engine_parity_stop_narrower_than_five_spreads_is_refused(make_bars):
    bars = make_bars([100] * 4, spread=0.1)
    assert simulate(bars, one(4, 0, 1, stop=99.7, rr=1.0), FREE, Rules()).empty
    assert len(simulate(bars, one(4, 0, 1, stop=99.5, rr=1.0), FREE, Rules())) == 1


def test_pms_10_engine_parity_wednesday_night_costs_three(make_bars):
    bars = make_bars([100] * 24, start="2024-01-10T21:30:00Z")  # Wednesday; the broker day ends 22:00 UTC
    cost = FREE._replace(swap_long=-1e-4)
    got = simulate(bars, one(24, 0, 1, stop=99.0, rr=5.0), cost, Rules(intraday=False))
    assert got.r[0] == pytest.approx(-3 * 1e-4 * 100)


def test_costs_come_from_the_terminal_spec(tmp_path):
    from propfinder.data.mt5 import save_spec
    save_spec(tmp_path, "EURUSD", {"point": 1e-5, "swap_mode": 1, "swap_long": -7.7, "swap_short": 0.04,
                                   "swap_rollover3days": 3})
    c = for_symbol(tmp_path, "EURUSD", price=1.1)
    assert c.swap_long == pytest.approx(-7.7e-5 / 1.1)
    assert c.swap_short == 0.0  # today's credit says nothing about the years before
    assert c.triple == 2  # MT5 counts from Sunday, Python from Monday
    assert c.commission > 0
    coin = for_symbol(tmp_path, "XRPUSD", price=0.5)  # research only: charged like the broker's other coins
    assert coin.swap_long == coin.swap_short < 0


def test_pms_4_no_lookahead_a_new_signal_replaces_the_resting_order(make_bars):
    """The second order fills first. Whether the first would fill later must not decide if the second is taken."""
    path = [100, 100, 100, 99.4, 99.4, 98.4, 98.4, 98.4]
    o = Orders.empty(8)
    for i, limit in ((0, 98.5), (2, 99.5)):
        o.side[i], o.stop[i], o.rr[i], o.limit[i], o.valid[i] = 1, limit - 1, 1.0, limit, 7
    got = simulate(make_bars(path), o, FREE, Rules())
    assert got.signal_i.tolist() == [2]
    assert got.entry[0] == pytest.approx(99.5)


def test_pms_4_no_lookahead_noise_pays_nothing():
    """On prices without memory and without costs every setup must average zero."""
    from worlds import World

    from propfinder.methods.context import Context
    from propfinder.methods.library import STARTERS, trades
    from propfinder.workers import attempt

    def collect():
        found = {}
        for seed in range(4):
            world = World(9000 + seed, days=(700, 1, 1), symbols=("EURUSD", "GBPUSD"))
            s = world.series("EURUSD", 2**40)
            for tf in ("5m", "15m", "30m"):
                ctx = Context(s.bars, tf, pair=lambda w=world: (w.series("GBPUSD", 2**40).bars, 1))
                for spec in STARTERS:
                    if spec["tf"] == tf and "EURUSD" in spec["universe"]:
                        r = trades(spec, s.bars, s.costs, ctx=ctx).r
                        found.setdefault((spec["setup"]["block"], tf), []).append(r)
        return found

    found = attempt(collect)  # this machine miscalculates at times
    t = {k: r.mean() / r.std() * np.sqrt(len(r)) for k, r in ((k, pd.concat(v)) for k, v in found.items())}
    assert len(t) >= 50
    assert max(t.values()) < 4, sorted(t.items(), key=lambda x: -x[1])[:5]


def test_pms_10_engine_parity_day_trades_end_when_a_market_closes_early(make_bars):
    """European indices stop quoting before 23:45 broker time, so the day ends at the next day's first price."""
    first = make_bars([100.0] * 30, start="2024-06-03T17:30:00Z")
    second = make_bars([103.0] * 30, start="2024-06-04T06:00:00Z")
    bars = pd.concat([first, second], ignore_index=True)
    got = simulate(bars, one(60, 3, 1, stop=99.0, rr=9.0), FREE, Rules())
    assert got.reason.tolist() == ["time"] and got.exit_i.tolist() == [30] and got.r.tolist() == [3.0]
    o = one(60, 28, 1, stop=98.0, rr=9.0)
    o.limit[28], o.valid[28] = 200.0, 10
    assert simulate(bars.iloc[:60], o, FREE, Rules()).entry_i.tolist() == [29]
