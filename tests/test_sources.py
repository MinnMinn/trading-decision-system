import io
import lzma
import struct
import zipfile

import numpy as np
import pytest

from propfinder.data import binance, dukascopy
from propfinder.data.fetch import BadData, fetch
from propfinder.data.store import Store

DAY = 1_709_596_800  # 2024-03-05T00:00:00Z
AGG = "agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker\n"


def zipped(text, name="x.csv"):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(name, text)
    return out.getvalue()


def candles(prices):
    """Dukascopy minute candles: seconds, open, close, low, high, volume."""
    return lzma.compress(b"".join(struct.pack(">5if", 60 * i, p, p, p - 1, p + 1, 1.5) for i, p in enumerate(prices)))


def test_pms_1_data_normalized_dukascopy_minutes_become_utc_bars_with_spread():
    bid, ask = candles([108500] * 10), candles([108510] * 10)
    df = dukascopy.bars(bid, ask, DAY, 1e5, 300)
    assert df.ts.tolist() == [DAY, DAY + 300]
    assert df.open[0] == pytest.approx(1.085)
    assert df.spread[0] == pytest.approx(0.0001)
    assert df.buy.isna().all()  # no real buy/sell side in spot forex


def test_pms_1_data_normalized_flat_minutes_without_volume_are_not_bars():
    flat = lzma.compress(b"".join(struct.pack(">5if", 60 * i, 1, 1, 1, 1, 0.0) for i in range(10)))
    assert dukascopy.bars(flat, flat, DAY, 1e5, 300).empty


@pytest.mark.parametrize("header", [True, False])
def test_pms_1_data_normalized_binance_klines_carry_the_taker_side(header):
    head = ("open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,"
            "taker_buy_quote_volume,ignore\n") if header else ""
    df = binance.klines(zipped(head + f"{DAY * 1000},2,3,1,2.5,100,{DAY * 1000 + 299999},1,1,60,1,0\n"))
    assert df.ts.tolist() == [DAY]
    assert (df.buy[0], df.sell[0], df.volume[0]) == (60, 40, 100)


def test_pms_1_data_normalized_repeating_a_day_adds_nothing(tmp_path):
    df = dukascopy.bars(candles([108500] * 10), candles([108510] * 10), DAY, 1e5, 300)
    store = Store(tmp_path)
    store.write("dukascopy", "EURUSD", "5m", df)
    store.write("dukascopy", "EURUSD", "5m", df)
    assert len(store.read("dukascopy", "EURUSD", "5m")) == 2
    assert store.symbols("dukascopy") == ["EURUSD"]


def test_pms_1_data_normalized_ticks_know_who_was_the_aggressor():
    text = AGG + f"1,2.0,5,1,1,{DAY * 1000},true\n2,2.1,7,2,2,{DAY * 1000 + 5},false\n"
    ticks = np.concatenate(list(binance.ticks(zipped(text))))
    assert ticks["ts"].tolist() == [DAY, DAY]
    assert ticks["buy"].tolist() == [False, True]  # the maker was the buyer, so the seller was aggressive


@pytest.mark.parametrize("blob", [b"not a zip", zipped("a,b\n1,2\n"), zipped(AGG + "1,x,5,1,1,1,true\n"),
                                  zipped(AGG + f"1,-2,5,1,1,{DAY * 1000},true\n")])
def test_sec_8_malformed_tick_files_are_rejected(blob):
    with pytest.raises(BadData):
        list(binance.ticks(blob))


def test_sec_8_malformed_dukascopy_is_rejected():
    for blob in (b"junk", lzma.compress(b"123")):
        with pytest.raises(BadData):
            dukascopy.bars(blob, blob, DAY, 1e5, 300)


def test_sec_8_decompression_bomb_is_rejected():
    bomb = lzma.compress(b"\0" * (dukascopy.MAX_RAW + 24))
    with pytest.raises(BadData):
        dukascopy.bars(bomb, bomb, DAY, 1e5, 300)


def test_sec_8_oversized_download_is_rejected():
    class Reply(io.BytesIO):
        status = 200

    with pytest.raises(BadData, match="larger"):
        fetch("https://example.invalid/x", 10, opener=lambda req, timeout: Reply(b"x" * 11))
    with pytest.raises(BadData, match="https"):
        fetch("file:///c:/x", 10)


def test_a_coin_is_tested_only_once_its_history_is_complete(tmp_path):
    import pandas as pd

    from propfinder.data import pull
    from propfinder.data.store import COLUMNS, Store
    from propfinder.footprint import FOOTPRINT
    from propfinder.market import StoreMarket
    bar = pd.DataFrame({c: [1.0] for c in COLUMNS} | {"ts": [1_600_000_200]})
    Store(tmp_path).write("binance", "XRPUSD", "5m", bar)
    fp = pd.DataFrame({c: [1.0] for c in FOOTPRINT} | {"ts": [1_600_000_200]})
    Store(tmp_path, FOOTPRINT).write("binance", "XRPUSD", "5m", fp)
    months = [p for p in pull._periods() if len(p) == 7]
    for kind in ("klines", "footprints"):
        assert not StoreMarket(tmp_path).available("XRPUSD")
        for p in months:
            path = pull._marker(tmp_path, kind, "XRPUSD", p)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
    assert StoreMarket(tmp_path).available("XRPUSD") and StoreMarket(tmp_path).available("XRPUSD", True)


def test_sec_8_a_big_month_goes_to_disk_and_is_still_checked(monkeypatch):
    """Held in memory, a month of trades took over a gigabyte, and the machine ran out."""
    import hashlib
    body = zipped(AGG + f"1,2.0,5,1,1,{DAY * 1000},true\n")
    served = {"sum": hashlib.sha256(body).hexdigest()}

    class Reply(io.BytesIO):
        def read(self, n=-1):
            assert 0 <= n <= 2**20  # never the whole file at once
            return super().read(n)

    def opener(request, timeout):
        return Reply(f"{served['sum']}  x.zip".encode() if request.full_url.endswith("CHECKSUM") else body)

    monkeypatch.setattr(binance, "fetch", lambda *a, **k: fetch(*a, **k, opener=opener))
    with binance.trades_file("BTCUSD", "2021-01") as fh:
        assert len(np.concatenate(list(binance.ticks(fh)))) == 1
    monkeypatch.setattr(binance, "MAX_ZIP", 10)
    with pytest.raises(BadData, match="larger"), binance.trades_file("BTCUSD", "2021-01"):
        pass
    monkeypatch.setattr(binance, "MAX_ZIP", 10**6)
    served["sum"] = "0" * 64
    with pytest.raises(BadData, match="checksum"), binance.trades_file("BTCUSD", "2021-01"):
        pass


def test_sec_8_a_redirect_may_not_leave_https():
    import urllib.request

    from propfinder.data.fetch import HttpsOnly
    with pytest.raises(BadData, match="https"):
        HttpsOnly().redirect_request(urllib.request.Request("https://example.invalid"), None, 302, "", {},
                                     "http://example.invalid/x")
