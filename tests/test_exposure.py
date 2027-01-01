import gzip
import json

import pandas as pd
import pytest

from propfinder.data.legacy import import_ftmo
from propfinder.data.store import Store
from propfinder.instruments import INSTRUMENTS
from propfinder.splits import EXPOSED_UNTIL, PRIOR_RESEARCH, SplitError, check_split, layer, split


def t(s):
    return int(pd.Timestamp(s, tz="UTC").timestamp())


def test_pms_32_exposed_time_is_never_sealed():
    for symbol, until in EXPOSED_UNTIL.items():
        assert split(symbol).sealed[0] >= until, symbol
        assert layer(symbol, until - 1) != "sealed"
    assert {"XAUUSD", "US500", "BTCUSD", "ETHUSD"} <= set(EXPOSED_UNTIL)


def test_pms_32_a_split_that_seals_exposed_time_is_refused():
    s = split("XAUUSD")
    with pytest.raises(SplitError, match="exposed"):
        check_split("XAUUSD", s._replace(sealed=(t("2025-01-01"), None), confirmation=(s.confirmation[0], t("2025-01-01"))))


def test_pms_32_layers_are_ordered_and_never_overlap():
    for symbol in INSTRUMENTS:
        s = split(symbol)
        assert s.discovery[1] == s.confirmation[0] < s.confirmation[1] == s.sealed[0]
    assert [layer("EURUSD", t(d)) for d in ("2021-12-31", "2022-01-01", "2023-12-31", "2024-01-01")] == [
        "discovery", "confirmation", "confirmation", "sealed"]


def test_pms_32_what_was_already_tried_is_on_record():
    assert sum(p["tests"] for p in PRIOR_RESEARCH) == 216
    assert all(p["outcome"] for p in PRIOR_RESEARCH)


def test_pms_1_stored_ftmo_bars_are_imported_with_recorded_spread(tmp_path):
    src = tmp_path / "history"
    folder = src / "ftmo" / "ohlcv.XAUUSD.5m"
    folder.mkdir(parents=True)
    candles = [{"time": f"2024-01-02T10:{m:02d}:00Z", "open": 2000.0, "high": 2001.0, "low": 1999.0, "close": 2000.0,
                "volume": 5.0} for m in (0, 5, 10)]
    (folder / "2024.json.gz").write_bytes(gzip.compress(json.dumps({"year": 2024, "candles": candles}).encode()))
    (folder / "index.json").write_text("{}")
    costs = src / "costs" / "ftmo"
    costs.mkdir(parents=True)
    spec = {"point": 0.01, "recorded_spread_m15": {"median_points": 17, "by_utc_hour": [{"h": 10, "n": 9, "median": 20}]}}
    (costs / "symbolspec.XAUUSD.json").write_text(json.dumps(spec))
    store = Store(tmp_path / "market")
    assert import_ftmo(store, src, "XAUUSD", "5m") == 3
    assert import_ftmo(store, src, "XAUUSD", "5m") == 3
    got = store.read("ftmo", "XAUUSD", "5m")
    assert len(got) == 3 and got.ts.iloc[0] == t("2024-01-02T10:00:00")
    assert got.spread.iloc[0] == pytest.approx(0.20)
    assert got.buy.isna().all()
