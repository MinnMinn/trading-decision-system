import json
from types import SimpleNamespace

import pytest

from propfinder.instruments import EXECUTABLE
from propfinder.live.brakes import Brakes
from propfinder.live.guards import MAX_RISK, Order, refuse, volume_for
from propfinder.live.news import Calendar

DEMO = SimpleNamespace(trade_mode=0, equity=100_000.0, trade_allowed=True)
SPEC = {"trade_tick_size": 1e-5, "trade_tick_value": 1.0, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 50.0}
GOOD = Order("EURUSD", 1, 1.0, 1.1000, 1.0950)  # 500 points at 1 USD: 500 USD, 0.5 %


def test_pms_20_order_guards_accepts_a_proper_order():
    assert refuse(GOOD, DEMO, SPEC) is None


@pytest.mark.parametrize("order, account, why", [
    (GOOD, SimpleNamespace(**{**vars(DEMO), "trade_mode": 2}), "demo"),
    (GOOD, SimpleNamespace(**{**vars(DEMO), "trade_mode": 1}), "demo"),  # contest accounts are not demo either
    (GOOD, None, "demo"),
    (GOOD._replace(symbol="TSLA"), DEMO, "danh sách"),
    (GOOD._replace(symbol="XRPUSD"), DEMO, "danh sách"),
    (GOOD._replace(stop=0.0), DEMO, "stop"),
    (GOOD._replace(stop=float("nan")), DEMO, "stop"),
    (GOOD._replace(stop=1.1010), DEMO, "stop"),  # on the wrong side
    (GOOD._replace(volume=2.01), DEMO, "rủi ro"),
    (GOOD._replace(volume=0.0), DEMO, "khối lượng"),
    (GOOD._replace(volume=51.0, stop=1.09999), DEMO, "khối lượng"),
])
def test_pms_20_order_guards_refuse(order, account, why):
    assert why in refuse(order, account, SPEC)


def test_pms_20_order_guards_risk_boundary_and_sizing():
    assert MAX_RISK == 0.01
    assert refuse(GOOD._replace(volume=2.0), DEMO, SPEC) is None  # exactly 1 %
    v = volume_for(0.01, 1.1000, 1.0950, 100_000, SPEC)
    assert v == 2.0
    assert volume_for(0.01, 1.1000, 1.0951, 100_000, SPEC) == 2.04  # rounded down, never up
    assert volume_for(0.0001, 1.1, 1.0, 1_000, SPEC) == 0.0  # the smallest lot would already risk too much
    assert volume_for(0.05, 1.1000, 1.0950, 100_000, SPEC) == 2.0  # a larger wish is cut to 1 %


def test_sec_1_there_is_no_real_money_switch():
    """No argument or setting lets a non-demo account through."""
    import inspect

    from propfinder.live import guards
    assert set(inspect.signature(refuse).parameters) == {"order", "account", "spec"}
    assert "environ" not in inspect.getsource(guards)
    assert {"US500", "XAUUSD", "BTCUSD"} <= EXECUTABLE


DAY = 1_704_880_800  # 2024-01-10T10:00Z


def test_pms_21_brakes_daily(tmp_path):
    b = Brakes(tmp_path / "b.json")
    b.update(DAY, 100_000)
    assert b.refuse(0.01, 0.0) is None
    b.update(DAY + 60, 97_500.01)
    assert b.refuse(0.01, 0.0) is None
    b.update(DAY + 120, 97_500)
    assert "ngày" in b.refuse(0.01, 0.0)
    b.update(DAY + 180, 99_000)
    assert "ngày" in b.refuse(0.01, 0.0)  # a recovery does not reopen the day
    b.update(DAY + 11 * 3600, 99_000)
    assert b.refuse(0.01, 0.0)
    b.update(DAY + 12 * 3600, 99_000)  # 22:00Z: a new broker day
    assert b.refuse(0.01, 0.0) is None


def test_pms_21_brakes_total_needs_a_person(tmp_path):
    path = tmp_path / "b.json"
    b = Brakes(path)
    b.update(DAY, 100_000)
    b.update(DAY + 86400, 92_000.01)
    assert "tổng" not in (b.refuse(0.001, 0.0) or "")
    b.update(DAY + 86460, 92_000)
    b = Brakes(path)  # a restart changes nothing
    b.update(DAY + 9 * 86400, 120_000)
    assert "tổng" in b.refuse(0.001, 0.0)
    with pytest.raises(PermissionError):
        b.release("yes")
    b.release("TOI DONG Y BAT LAI", equity=95_000)
    assert b.refuse(0.001, 0.0) is None


def test_pms_21_brakes_open_risk_cap(tmp_path):
    b = Brakes(tmp_path / "b.json")
    b.update(DAY, 100_000)
    assert b.refuse(0.01, 0.01) is None  # exactly 2 %
    assert "đang mở" in b.refuse(0.01, 0.0101)


def test_pms_21_brakes_unreadable_state_blocks(tmp_path):
    path = tmp_path / "b.json"
    path.write_text("{broken")
    b = Brakes(path)
    b.update(DAY, 100_000)
    assert b.refuse(0.001, 0.0)
    assert Brakes(tmp_path / "new.json").refuse(0.001, 0.0)  # equity not seen yet


def feed(*events):
    return json.dumps([{"title": t, "country": c, "date": d, "impact": i, "forecast": "", "previous": ""}
                       for t, c, d, i in events]).encode()


WEEK = feed(("Bank Holiday", "JPY", "2024-01-08T00:00:00-05:00", "Holiday"),
            ("CPI", "USD", "2024-01-11T08:30:00-05:00", "High"),
            ("PPI", "USD", "2024-01-11T08:45:00-05:00", "High"),
            ("Speech", "EUR", "2024-01-11T10:00:00-05:00", "Medium"),
            ("Odd", "GBP", "2024-01-11T12:00:00-05:00", "???"))
CPI = 1_704_979_800


@pytest.fixture
def calendar(tmp_path):
    c = Calendar(tmp_path / "news.json", lambda: WEEK)
    c.refresh(CPI - 3600)
    return c


@pytest.mark.parametrize("seconds, blocked", [
    (-601, False), (-600, True), (0, True), (600, True), (601, True),  # the second release keeps the window closed
    (900 + 600, True), (900 + 601, False)])
def test_pms_22_news_window_boundaries(calendar, seconds, blocked):
    assert bool(calendar.refuse("EURUSD", CPI + seconds)) is blocked


def test_pms_22_news_relevance(calendar):
    assert calendar.refuse("XAUUSD", CPI) and calendar.refuse("US500", CPI)
    assert calendar.refuse("EURJPY", CPI) is None
    assert calendar.refuse("EURUSD", 1_704_985_200) is None  # medium impact
    assert calendar.refuse("GBPUSD", 1_704_992_400)  # an unknown impact is not treated as low


def test_pms_22_news_missing_or_old_calendar_blocks(tmp_path, calendar):
    assert "lịch tin" in Calendar(tmp_path / "none.json", lambda: WEEK).refuse("EURUSD", CPI - 7200)
    assert calendar.refuse("EURUSD", CPI + 8 * 3600) is None
    assert "lịch tin" in calendar.refuse("EURUSD", CPI + 24 * 3600)  # fetched too long ago
    for body in (b"[]", b"<html>", feed(("x", "USD", "not a date", "High"))):
        c = Calendar(tmp_path / "bad.json", lambda body=body: body)
        c.refresh(CPI)
        assert "lịch tin" in c.refuse("EURUSD", CPI)


def test_pms_22_news_last_weeks_file_does_not_count(tmp_path):
    c = Calendar(tmp_path / "n.json", lambda: WEEK)
    later = CPI + 7 * 86400
    c.refresh(later)
    assert "lịch tin" in c.refuse("EURUSD", later)


def test_pms_22_news_failed_refresh_keeps_the_last_good_file(tmp_path):
    answers = [WEEK, None]
    c = Calendar(tmp_path / "n.json", lambda: answers.pop(0))
    c.refresh(CPI - 3600)
    c.refresh(CPI)
    assert c.refuse("EURUSD", CPI + 3 * 3600) is None
    assert Calendar(tmp_path / "n.json", lambda: None).refuse("EURUSD", CPI)  # also after a restart
