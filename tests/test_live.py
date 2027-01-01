import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from worlds import World

from propfinder.data.store import Store
from propfinder.follow import follow_list
from propfinder.ledger import Ledger
from propfinder.live.feed import LiveMarket, coin_bars
from propfinder.live.runner import Runner
from propfinder.methods.library import GRAMMAR, trades
from propfinder.pipeline import Pipeline

SPEC = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock", "hour": 10},
                       "stop": {"kind": "atr"}, "target": {"kind": "rr"}})
ID = GRAMMAR.method_id(SPEC)


class Moving(World):
    def refresh(self, symbol, now):
        return True


class Recorder:
    """Stands in for the executor."""

    def __init__(self):
        self.wishes, self.watched, self.done = [], 0, []

    def submit(self, wish, risk, now, clock=None):
        self.wishes.append((now, wish, risk))

    def watch(self, now, bars):
        self.watched += 1
        self.seen = set(bars)

    def trades(self):
        return self.done


def follow(folder, demo=True, **more):
    entry = {"id": ID, "specs": [SPEC], "start": WORLD.layers.sealed[0], "risk": 0.005, "demo": demo, "label": "ĐẠT",
             "expected": {"mean": 0.0, "floor": {"20": -9.0}}} | more
    (folder / "follow.json").write_text(json.dumps([entry]), encoding="utf-8")


WORLD = Moving(2, days=(60, 30, 30), edge=1e-4)


def run_days(runner, days):
    for now in range(WORLD.layers.sealed[0], WORLD.layers.sealed[0] + days * 86400, 300):
        runner.step(now + 4)


def test_pms_19_signal_parity_a_passing_method_reaches_demo_with_the_backtest_signals(tmp_path):
    follow(tmp_path)
    ex = Recorder()
    run_days(Runner(tmp_path, WORLD, ex), 5)
    s = WORLD.series("EURUSD", WORLD.layers.sealed[0] + 5 * 86400)
    want = trades(SPEC, s.bars, s.costs, start=WORLD.layers.sealed[0])
    assert [n for n, _, _ in ex.wishes][:len(want)] == [int(s.bars.ts[i]) + 300 for i in want.signal_i]
    assert [w.side for _, w, _ in ex.wishes][:len(want)] == want.side.tolist() and len(want) >= 3
    assert all(r == 0.005 for _, _, r in ex.wishes)
    state = json.loads((tmp_path / "live.json").read_text("utf-8"))
    assert state["methods"][ID]["label"] == "ĐẠT" and len(state["methods"][ID]["paper"]) >= 2


def test_pms_29_labels_a_method_that_has_not_passed_gets_paper_only(tmp_path):
    follow(tmp_path, demo=False, label="Ứng viên")
    ex = Recorder()
    run_days(Runner(tmp_path, WORLD, ex), 3)
    assert not ex.wishes and ex.watched
    assert json.loads((tmp_path / "live.json").read_text("utf-8"))["methods"][ID]["paper"]


def test_pms_26_decay_stops_demo_and_says_why(tmp_path):
    follow(tmp_path, expected={"mean": 5.0, "floor": {"20": 4.0}})
    ex = Recorder()
    runner = Runner(tmp_path, WORLD, ex)
    run_days(runner, 30)
    sent = len(ex.wishes)
    assert 18 <= sent < 30
    stopped = json.loads((tmp_path / "live.json").read_text("utf-8"))["methods"][ID]["stopped"]
    assert "tệ hơn" in stopped["reason"]


def test_pms_15_isolation_one_broken_symbol_does_not_stop_the_others(tmp_path):
    class Half(Moving):
        def refresh(self, symbol, now):
            if symbol == "GBPUSD":
                raise OSError("no quotes")
            return True
    other = GRAMMAR.normal({**SPEC, "universe": ["GBPUSD"]})
    follow(tmp_path, specs=[other, SPEC])
    ex = Recorder()
    runner = Runner(tmp_path, Half(2, days=(60, 30, 30), edge=1e-4), ex)
    run_days(runner, 2)
    assert {w.symbol for _, w, _ in ex.wishes} == {"EURUSD"}
    assert "no quotes" in json.loads((tmp_path / "live.json").read_text("utf-8"))["errors"][-1]["text"]


def test_only_confirmed_methods_are_followed_and_only_passed_ones_go_to_demo(tmp_path):
    ledger = Ledger(tmp_path / "ledger.jsonl")
    pipe = Pipeline(WORLD, ledger, tmp_path)
    t = pd.DataFrame({"r": [1.0, -1.0, 2.0] * 20, "entry_ts": range(60), "exit_ts": range(60), "mae": 0.5})
    coin = GRAMMAR.normal({**SPEC, "universe": ["XRPUSD"]})
    plan = {"risk": 0.0075, "program": "x"}
    for spec, ok in ((SPEC, True), (coin, True), (GRAMMAR.normal({**SPEC, "tf": "5m"}), False)):
        id_ = GRAMMAR.method_id(spec)
        ledger.add("trial", {"id": id_, "spec": spec, "passed": True, "family": "session"})
        pipe.specs[id_] = spec
        ledger.add("confirm", {"id": id_, "passed": ok, **({"plan": plan} if ok else {})})
        pipe._save(id_, "confirmation", t)
    ledger.add("sealed_result", {"id": ID, "label": "ĐẠT"})
    ledger.add("sealed_result", {"id": GRAMMAR.method_id(coin), "label": "ĐẠT"})
    got = {f["id"]: f for f in follow_list(pipe)}
    assert len(got) == 2
    assert got[ID]["demo"] and got[ID]["risk"] == 0.0075 and got[ID]["expected"]["floor"]
    assert not got[GRAMMAR.method_id(coin)]["demo"]  # no such symbol at the broker
    assert follow_list(pipe) == list(got.values()) and len(ledger.of_kind("follow")) == 2  # written down once


@pytest.fixture
def stored(tmp_path, make_bars):
    rng = np.random.default_rng(0)
    day0 = pd.Timestamp("2026-11-02T00:00Z")
    bars = make_bars(1.1 + np.cumsum(rng.normal(0, 1e-5, 288 * 60)), start=str(day0))
    Store(tmp_path).write("mt5", "EURUSD", "5m", bars)
    (tmp_path / "spreads").mkdir()
    np.savez(tmp_path / "spreads" / "EURUSD.npz", hourly=np.full(24, 2e-5), price=1.1)
    (tmp_path / "specs").mkdir()
    spec = {"swap_mode": 1, "swap_long": -5.0, "swap_short": 1.0, "point": 1e-5, "swap_rollover3days": 3}
    (tmp_path / "specs" / "EURUSD.json").write_text(json.dumps(spec))
    return tmp_path, bars


def test_live_bars_continue_the_stored_history_with_closed_bars_only(stored):
    root, bars = stored
    last = int(bars.ts.iloc[-1])
    asked = []

    def source(symbol, since):
        asked.append(since)
        ts = np.arange(since, last + 1801, 300)[:2]  # a short reply, so several are needed
        return pd.DataFrame({"ts": ts, **dict.fromkeys(("open", "high", "low", "close"), 1.2), "volume": 1.0,
                             "buy": np.nan, "sell": np.nan})

    m = LiveMarket(root, source, since=int(bars.ts.iloc[0]))
    now, before = last + 1504, len(m.series("EURUSD", 2**40).bars)
    assert m.refresh("EURUSD", now)
    got = m.series("EURUSD", now).bars
    assert asked == [last + 300, last + 900]
    assert got.ts.iloc[-1] == last + 1200 and len(got) == before + 4
    assert got.spread.iloc[-1] == pytest.approx(2e-5 * 1.2 / 1.1)
    assert not m.refresh("EURUSD", now + 7200)  # the newest bar is missing, so nothing may be decided
    assert len(m.series("EURUSD", 2**40).bars) == before + 6


def test_coin_bars_are_validated():
    row = [1798776600000, "1.0", "2.0", "0.5", "1.5", "10", 1798776899999, "0", 3, "4", "0", "0"]
    got = coin_bars("XRPUSD", 1798776600, lambda url, size: json.dumps([row]).encode())
    assert got.iloc[0][["ts", "high", "volume", "buy", "sell"]].tolist() == [1798776600, 2.0, 10.0, 4.0, 6.0]
    for body in (b"<html>", b'{"code": 1}', json.dumps([row[:5]]).encode(), json.dumps([[*row[:2], "-1", *row[3:]]]).encode()):
        with pytest.raises(ValueError):
            coin_bars("XRPUSD", 1798776600, lambda url, size, body=body: body)


def test_recent_days_are_pulled_day_by_day_and_empty_ones_are_asked_again(tmp_path):
    from propfinder.data.pull import _mark, _marker, _periods
    got = list(_periods(today=pd.Timestamp("2027-01-03").date()))
    assert got[0] == "2020-01" and "2026-11" in got and "2026-12" not in got
    assert got[-1] == "2027-01-02" and "2026-12-01" in got and len(set(got)) == len(got)
    path = _marker(tmp_path, "klines", "XRPUSD", "2026-12-31")
    _mark(path, 0)
    assert not path.exists()
    _mark(path, 288)
    assert path.exists()


def test_the_research_clock_stands_still_within_a_day(tmp_path):
    from propfinder.market import StoreMarket
    a = StoreMarket(tmp_path)
    assert a.now % 86400 == 0 and isinstance(a.now, int)
    assert SimpleNamespace(now=a.now).now == StoreMarket(tmp_path).now


def test_pms_26_decay_judges_demo_trades_too(tmp_path):
    follow(tmp_path, expected={"mean": 0.3, "floor": {"20": -0.5}})
    ex = Recorder()
    start = WORLD.layers.sealed[0]
    ex.done = [{"method": ID, "symbol": "EURUSD", "state": "closed", "decided": start + i, "closed": start + i, "r": -1.0}
               for i in range(20)] + [{"method": ID, "symbol": "GBPUSD", "state": "open", "decided": start}]
    run_days(Runner(tmp_path, WORLD, ex), 1)
    stopped = json.loads((tmp_path / "live.json").read_text("utf-8"))["methods"][ID]["stopped"]
    assert "Lệnh demo" in stopped["reason"]
    assert ex.seen == {"GBPUSD"}  # a position that is still open keeps getting its prices


@pytest.mark.parametrize(("block", "late"), [("absorption", True), ("stacked", True), ("trapped", True),
                                             ("delta_thrust", False), ("delta_divergence", False)])
def test_methods_that_need_trades_inside_bars_are_a_day_late_and_send_no_orders(tmp_path, block, late):
    spec = GRAMMAR.normal({**SPEC, "universe": ["BTCUSD"], "setup": {"block": block}})
    id_ = GRAMMAR.method_id(spec)
    ledger = Ledger(tmp_path / "ledger.jsonl")
    pipe = Pipeline(WORLD, ledger, tmp_path)
    pipe.specs[id_] = spec
    ledger.add("confirm", {"id": id_, "passed": True, "plan": {"risk": 0.005, "program": "x"}})
    pipe._save(id_, "confirmation", pd.DataFrame({"r": [1.0, -1.0] * 30, "entry_ts": range(60), "exit_ts": range(60)}))
    ledger.add("sealed_result", {"id": id_, "label": "ĐẠT"})
    got = follow_list(pipe)[0]
    assert got["late"] is late and got["demo"] is not late


def test_pms_15_isolation_bad_prices_or_journal_rows_do_not_stop_the_care_for_positions(tmp_path):
    class Broken(Moving):
        def series(self, symbol, end):
            if symbol == "GBPUSD":
                raise OSError("unreadable file")
            return super().series(symbol, end)

    follow(tmp_path)
    ex = Recorder()
    ex.done = [{"method": ID, "symbol": "GBPUSD", "state": "open", "decided": 0},
               {"method": ID, "symbol": "EURUSD", "state": "closed", "decided": 2**40}]  # a closed row without a result
    runner = Runner(tmp_path, Broken(2, days=(60, 30, 30), edge=1e-4), ex)
    run_days(runner, 1)
    assert ex.watched == 288 and ex.seen == {"EURUSD"}
