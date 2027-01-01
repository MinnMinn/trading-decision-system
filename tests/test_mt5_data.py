import logging
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from propfinder.data import mt5
from propfinder.data.store import Store


def server(text):
    """Epoch seconds as MT5 reports them: the server's wall clock read as if it were UTC."""
    return int(pd.Timestamp(text, tz="UTC").timestamp())


@pytest.mark.parametrize("wall, utc", [
    ("2024-01-08 00:10", "2024-01-07T22:10Z"),  # winter: server is UTC+2
    ("2024-03-18 00:10", "2024-03-17T21:10Z"),  # US clocks changed, Europe's not yet: UTC+3
    ("2024-07-08 00:10", "2024-07-07T21:10Z"),
    ("2024-10-29 12:00", "2024-10-29T09:00Z"),  # Europe changed back, US not yet
    ("2024-11-05 12:00", "2024-11-05T10:00Z"),
])
def test_pms_1_data_normalized_server_clock_to_utc(wall, utc):
    assert mt5.to_utc(np.array([server(wall)]))[0] == int(pd.Timestamp(utc).timestamp())


def test_pms_1_data_normalized_round_trip_except_the_repeated_hour():
    t = np.arange(server("2024-01-01"), server("2025-01-01"), 3600)
    back = mt5.to_server(mt5.to_utc(t))
    assert (back != t).sum() <= 1


class FakeTerminal:
    TIMEFRAME_M5 = 5
    COPY_TICKS_INFO = 1

    def __init__(self):
        self.asked = []

    def account_info(self):
        return SimpleNamespace(login=531299123, server="FTMO-Demo", trade_mode=0, name="Somebody")

    def symbol_select(self, name, on):
        return True

    def symbol_info(self, name):
        return SimpleNamespace(point=1e-5, trade_contract_size=1e5, trade_tick_value=1.0, trade_tick_size=1e-5,
                               volume_min=0.01, volume_step=0.01, volume_max=50.0, swap_mode=1, swap_long=-7.7,
                               swap_short=0.04, swap_rollover3days=3, trade_stops_level=0)

    def copy_rates_range(self, name, tf, a, b):
        self.asked.append((a, b))
        a = int(a.timestamp())
        ts = np.arange(a, a + 3000, 300)
        return np.array([(t, 1.1, 1.2, 1.0, 1.15, 10, 50, 0) for t in ts],
                        dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8"),
                               ("tick_volume", "u8"), ("spread", "i4"), ("real_volume", "u8")])

    def last_error(self):
        return (1, "ok")


def test_pms_1_data_normalized_mt5_bars_use_measured_spread_not_the_bar_field(tmp_path):
    store = Store(tmp_path)
    hourly = np.full(24, 0.00012)
    n = mt5.pull_bars(FakeTerminal(), store, "EURUSD", 2023, 2023, hourly, price=1.15)
    df = store.read("mt5", "EURUSD", "5m")
    assert len(df) == n == 10
    assert df.spread.to_numpy() == pytest.approx(np.full(10, 0.00012))
    assert df.ts[0] == int(pd.Timestamp("2022-12-31T22:00Z").timestamp())


def test_sec_2_no_account_number_in_logs_or_files(tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    spec = mt5.read_spec(FakeTerminal(), "EURUSD")
    mt5.save_spec(tmp_path, "EURUSD", spec)
    mt5.pull_bars(FakeTerminal(), Store(tmp_path), "EURUSD", 2023, 2023, np.full(24, 1e-4), price=1.15)
    text = caplog.text + "".join(p.read_text("utf-8") for p in tmp_path.rglob("*.json"))
    assert caplog.records
    assert "531299123" not in text and "Somebody" not in text


def test_pms_1_data_normalized_hourly_spread_from_ticks():
    t = np.array([0, 10, 20, 3600]) + server("2024-01-08 02:00")
    ticks = np.array([(x, 1.0, 1.0 + s) for x, s in zip(t, (1e-4, 1e-4, 9e-4, 3e-4), strict=True)],
                     dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8")])
    hourly = mt5.hourly_spread(ticks)
    assert hourly[0] == pytest.approx(1e-4 + (9e-4 - 1e-4) / 2)  # 75th percentile: fills are not at the best moment
    assert hourly[1] == pytest.approx(3e-4)
    assert np.isfinite(hourly).all()  # an hour never seen takes the worst hour
    assert hourly[5] == pytest.approx(hourly[:2].max())


def test_pms_1_data_normalized_history_still_loading_is_asked_again(tmp_path):
    class Slow(FakeTerminal):
        def copy_rates_range(self, *a):
            got = super().copy_rates_range(*a)
            return None if len(self.asked) < 3 else got

    t = Slow()
    assert mt5.pull_bars(t, Store(tmp_path), "EURUSD", 2022, 2023, np.full(24, 1e-4), price=1.15, wait=0) == 20
    assert t.asked[0][0].year == 2023  # the terminal loads backwards from today, so the newest year is asked first
