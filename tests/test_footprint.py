import numpy as np
import pytest

from propfinder.data.binance import TICK
from propfinder.data.store import Store
from propfinder.footprint import FOOTPRINT, NoAggressor, build, build_stream, for_bars


def ticks(rows):
    return np.array(rows, TICK)


def random_ticks(n, seed=0):
    rng = np.random.default_rng(seed)
    out = np.empty(n, TICK)
    out["ts"] = np.sort(rng.integers(0, 3000, n))
    out["price"] = 100 + np.round(np.cumsum(rng.normal(0, 0.01, n)), 2)
    out["qty"], out["buy"] = rng.exponential(1, n), rng.random(n) < 0.5
    return out


def test_pms_3_footprint_totals_match_the_ticks():
    t = random_ticks(20_000)
    fp = build(t, 300, 0.02)
    for side, mask in (("buy", t["buy"]), ("sell", ~t["buy"])):
        for row in fp.itertuples():
            inside = mask & (t["ts"] // 300 * 300 == row.ts)
            assert getattr(row, side) == pytest.approx(t["qty"][inside].sum())
    assert fp.buy.sum() + fp.sell.sum() == pytest.approx(t["qty"].sum())


def test_pms_3_footprint_poc_and_edges():
    fp = build(ticks([(0, 100.0, 5, False), (10, 101.0, 1, True), (20, 102.0, 9, True), (30, 104.0, 2, True)]),
               300, 1.0).iloc[0]
    assert fp.poc == pytest.approx(102.5)  # middle of the level [102, 103)
    assert (fp.low_sell, fp.low_buy) == (5, 0)  # lowest quarter of the range
    assert (fp.high_buy, fp.high_sell) == (2, 0)


def test_pms_3_footprint_stacked_imbalance():
    """Three rising levels where buyers lift at least 3x what sellers hit one level below."""
    rows = [(0, 100.5, 1, False), (1, 101.5, 1, False), (2, 102.5, 1, False),
            (3, 101.5, 4, True), (4, 102.5, 4, True), (5, 103.5, 4, True)]
    fp = build(ticks(rows), 300, 1.0).iloc[0]
    assert fp.stack_buy == 3
    assert fp.stack_sell == 0


def test_pms_3_footprint_chunk_borders_do_not_split_a_bar():
    t = random_ticks(5_000, seed=1)
    whole = build(t, 300, 0.02)
    cut = build_stream([t[:777], t[777:3001], t[3001:]], 300, 0.02)
    assert np.allclose(whole.to_numpy(), cut.to_numpy())


def test_pms_3_footprint_rejected_without_a_real_side(make_bars, tmp_path):
    with pytest.raises(NoAggressor):
        for_bars(Store(tmp_path, FOOTPRINT), "mt5", "EURUSD", make_bars([1.1, 1.2]))


def test_pms_3_footprint_aligns_with_bars_and_leaves_gaps_empty(make_bars, tmp_path):
    bars = make_bars([1.0, 1.1, 1.2]).assign(buy=1.0, sell=1.0)
    store = Store(tmp_path, FOOTPRINT)
    fp = build(ticks([(bars.ts[1], 1.1, 5, True)]), 300, 0.01)
    store.write("binance", "XRPUSD", "5m", fp)
    got = for_bars(store, "binance", "XRPUSD", bars)
    assert len(got) == 3
    assert np.isnan(got.poc[0]) and np.isnan(got.poc[2]) and got.buy[1] == 5
