import pandas as pd
import pytest

from propfinder.data.quality import audit, dense_start, usable
from propfinder.data.store import Store

NOW = int(pd.Timestamp("2024-01-03T00:00:00Z").timestamp())


def kinds(df):
    return {i.kind for i in audit(df, 300, now=NOW)}


def test_pms_2_clean_series_has_no_issue(make_bars):
    assert audit(make_bars([1.0] * 50), 300, now=NOW) == []


def test_pms_2_each_defect_is_named(make_bars):
    df = make_bars([1.0, 1.1, 1.2, 1.3, 1.4, 1.5])
    assert kinds(df.drop(index=3)) == {"missing"}
    assert kinds(pd.concat([df, df.iloc[[5]]])) == {"duplicate"}
    assert "out_of_order" in kinds(df.iloc[[0, 2, 1, 3, 4, 5]])
    assert kinds(make_bars([1.0] * 3, start="2024-01-02T23:55:00Z")) == {"future"}
    bad = df.copy()
    bad.loc[2, "high"] = 0.5
    assert kinds(bad) == {"invalid"}


def test_pms_2_a_gap_is_reported_with_its_extent_and_never_filled(make_bars):
    df = make_bars([1.0] * 10).drop(index=[4, 5])
    (issue,) = audit(df, 300, now=NOW)
    assert (issue.kind, issue.count, issue.ts) == ("missing", 2, int(df.ts.iloc[3]) + 300)
    assert len(usable(df, 300, now=NOW)) == 8


def test_pms_2_the_weekend_close_is_not_a_defect(make_bars):
    fri = make_bars([1.0] * 3, start="2023-12-15T21:45:00Z")
    mon = make_bars([1.0] * 3, start="2023-12-17T22:00:00Z")
    week = pd.concat([fri, mon], ignore_index=True)
    assert kinds(week) == set()
    assert {i.kind for i in audit(week, 300, now=NOW, continuous=True)} == {"missing"}


def test_pms_2_usable_drops_defective_bars_only(make_bars):
    df = make_bars([1.0, 1.1, 1.2, 1.3])
    df.loc[1, "low"] = 9.0
    dirty = pd.concat([df, df.iloc[[3]], make_bars([1.0], start="2030-01-01T00:00:00Z")])
    assert list(usable(dirty, 300, now=NOW).close) == [1.0, 1.2, 1.3]


def test_pms_2_the_store_round_trips_across_years_and_overwrites_by_time(tmp_path, make_bars):
    store = Store(tmp_path)
    df = make_bars(range(1, 11), start="2023-12-31T23:30:00Z")
    store.write("src", "EURUSD", "5m", df)
    fix = df.iloc[[9]].assign(close=99.0, high=99.0)
    store.write("src", "EURUSD", "5m", fix)
    got = store.read("src", "EURUSD", "5m")
    assert len(got) == 10 and got.close.iloc[-1] == 99.0
    cut = int(df.ts.iloc[4])
    assert list(store.read("src", "EURUSD", "5m", end=cut).ts) == list(df.ts[:4])
    with pytest.raises(FileNotFoundError):
        store.read("src", "NOPE", "5m")


def test_pms_2_history_too_sparse_to_be_intraday_is_cut(make_bars):
    sparse = make_bars([1.0] * 300, start="2020-01-01T00:00:00Z", step=86400)
    dense = make_bars([1.0] * 20000, start="2021-03-01T00:00:00Z")
    got = dense_start(pd.concat([sparse, dense], ignore_index=True), 300)
    assert 0 <= got - int(dense.ts.iloc[0]) < 30 * 86400  # never a sparse bar; at most one partial block lost
    assert dense_start(sparse, 300) is None


def test_pms_2_data_quality_impossible_times_are_never_stored(make_bars, tmp_path):
    """One flipped bit turned a 2018 bar into a 2086 bar; the store must refuse it."""
    from propfinder.data.store import BadTime, Store
    good = make_bars([1.0, 1.1, 1.2])
    for wrong in (int(good.ts[1]) + 2**31, int(good.ts[1]) + 1, 5):
        bad = good.copy()
        bad.loc[1, "ts"] = wrong
        with pytest.raises(BadTime):
            Store(tmp_path).write("x", "EURUSD", "5m", bad)
    assert Store(tmp_path).symbols("x") == []


def test_pms_2_data_quality_an_empty_folder_is_not_a_symbol(tmp_path):
    from propfinder.data.store import Store
    (tmp_path / "bars" / "x" / "LTCUSD" / "5m").mkdir(parents=True)
    assert Store(tmp_path).symbols("x") == []


def test_pms_2_data_quality_bad_closing_bars_of_old_metals_are_dropped(make_bars):
    """FTMO's metal bars before October 2021 end most days with a price that never traded."""
    from propfinder.data.quality import drop_phantom_closes
    day = make_bars([100.0] * 12, start="2020-08-10T20:00:00Z")
    day.loc[11, ["low", "close"]] = 80.0
    after = make_bars([100.0] * 12, start="2020-08-10T22:05:00Z")
    bars = pd.concat([day, after], ignore_index=True)
    kept = drop_phantom_closes(bars, "metal")
    assert len(kept) == 23 and kept.low.min() == 100.0
    assert len(drop_phantom_closes(bars, "forex")) == 24
    later = bars.assign(ts=bars.ts + 2 * 365 * 86400)
    assert len(drop_phantom_closes(later, "metal")) == 24


def test_a_symbol_without_history_in_a_layer_is_skipped():
    from worlds import World

    from propfinder.methods.library import STARTERS
    from propfinder.pipeline import layer_trades
    w = World(1, days=(60, 60, 60))
    w.layers = w.layers._replace(discovery=(0, 1))
    t, _, _ = layer_trades({**STARTERS[0], "universe": ["EURUSD"]}, w, "discovery")
    assert t.empty


def test_dense_start_tolerates_one_thin_month(make_bars):
    full = make_bars([1.0] * (288 * 300))
    hole = full[(full.ts < full.ts[0] + 100 * 86400) | (full.ts > full.ts[0] + 138 * 86400)]
    assert dense_start(hole, 300) == full.ts[0]
    padded = full[(full.ts % 86400 == 0) | (full.ts > full.ts[0] + 200 * 86400)]
    assert dense_start(padded, 300) >= full.ts[0] + 195 * 86400
