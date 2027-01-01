import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from propfinder.data.mt5 import SPEC_FIELDS
from propfinder.engine import Orders, Rules, simulate
from propfinder.live.brakes import Brakes
from propfinder.live.broker import MAGIC, Broker, Refused
from propfinder.live.executor import Executor, live_stop
from propfinder.live.guards import Order
from propfinder.live.paper import Wish

T = 1_704_880_800  # Wednesday 2024-01-10T10:00Z
DONE, PLACED = 10009, 10008


class Terminal:
    """Behaves like the MetaTrader5 module for the calls the broker makes, including a lost reply."""
    TRADE_ACTION_DEAL, TRADE_ACTION_PENDING, TRADE_ACTION_SLTP, TRADE_ACTION_REMOVE = 1, 5, 6, 8
    ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_SELL_LIMIT = 0, 1, 2, 3
    ORDER_TIME_GTC, ORDER_TIME_SPECIFIED, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 2, 1, 2
    TRADE_RETCODE_DONE, TRADE_RETCODE_PLACED, DEAL_ENTRY_OUT = DONE, PLACED, 1

    def __init__(self):
        self.mode, self.equity, self.bid, self.ask = 0, 100_000.0, 1.1000, 1.1001
        self.sent, self.pos, self.pend, self.deals, self.lose_reply, self.ticket = [], [], [], [], False, 100

    def account_info(self):
        return SimpleNamespace(trade_mode=self.mode, equity=self.equity, trade_allowed=True, login=424242)

    def terminal_info(self):
        return SimpleNamespace(trade_allowed=True, connected=True)

    def symbol_select(self, name, on):
        return True

    def symbol_info(self, name):
        spec = dict.fromkeys(SPEC_FIELDS, 0) | {"trade_tick_size": 1e-5, "trade_tick_value": 1.0, "volume_min": 0.01,
                                               "volume_step": 0.01, "volume_max": 50.0, "point": 1e-5}
        return SimpleNamespace(**spec, digits=5)

    def symbol_info_tick(self, name):
        return SimpleNamespace(bid=self.bid, ask=self.ask)

    def order_send(self, q):
        self.sent.append(q)
        self.ticket += 1
        common = {"symbol": q.get("symbol"), "magic": q.get("magic"), "comment": q.get("comment"), "sl": q.get("sl"),
                  "tp": q.get("tp")}
        code = DONE
        if q["action"] == 1 and "position" in q:
            gone = [p for p in self.pos if p.ticket == q["position"]]
            self.pos = [p for p in self.pos if p.ticket != q["position"]]
            for p in gone:
                self.close_deal(p, q["price"])
        elif q["action"] == 1:
            self.pos.append(SimpleNamespace(ticket=self.ticket, identifier=self.ticket, type=q["type"],
                                            volume=q["volume"], price_open=q["price"], time=T, **common))
        elif q["action"] == 5:
            code = PLACED
            self.pend.append(SimpleNamespace(ticket=self.ticket, type=q["type"], volume_current=q["volume"],
                                             price_open=q["price"], **common))
        elif q["action"] == 6:
            for p in self.pos:
                if p.ticket == q["position"]:
                    p.sl = q["sl"]
        elif q["action"] == 8:
            self.pend = [p for p in self.pend if p.ticket != q["order"]]
        if self.lose_reply:
            self.lose_reply = False
            return None
        return SimpleNamespace(retcode=code, order=self.ticket, price=q.get("price"), comment="done")

    def close_deal(self, p, price):
        sign = 1 if p.type == 0 else -1
        self.deals.append(SimpleNamespace(position_id=p.identifier, entry=1, price=price, commission=-2.5, swap=0.0,
                                          fee=0.0, profit=sign * (price - p.price_open) * 1e5 * p.volume, time=T))

    def fill(self, ticket):
        o = next(x for x in self.pend if x.ticket == ticket)
        self.pend.remove(o)
        self.pos.append(SimpleNamespace(ticket=ticket, identifier=ticket, type=o.type - 2, volume=o.volume_current,
                                        price_open=o.price_open, time=T, symbol=o.symbol, magic=o.magic,
                                        comment=o.comment, sl=o.sl, tp=o.tp))

    def positions_get(self):
        return tuple(self.pos)

    def orders_get(self):
        return tuple(self.pend)

    def history_deals_get(self, position):
        return tuple(d for d in self.deals if d.position_id == position)

    def last_error(self):
        return (-10005, "timeout")


class News:
    reason = None

    def refuse(self, symbol, now):
        return self.reason


def wish(**more):
    return Wish("m1", "EURUSD", 1, None, 1.0950, None, 2.0, T + 300, 0, True)._replace(**more)


@pytest.fixture
def rig(tmp_path):
    t = Terminal()
    brakes = Brakes(tmp_path / "b.json")
    brakes.update(T, t.equity)
    news = News()

    def make():
        return Executor(Broker(t), brakes, news, tmp_path)
    return SimpleNamespace(t=t, make=make, x=make(), news=news, brakes=brakes, folder=tmp_path)


def bars(closes, start=T):
    c = np.asarray(closes, float)
    return pd.DataFrame({"ts": start + 300 * np.arange(len(c)), "open": c, "high": c + 1e-4, "low": c - 1e-4,
                         "close": c, "spread": np.full(len(c), 1e-4)})


def events(rig):
    return [json.loads(x) for x in (rig.folder / "orders.jsonl").read_text("utf-8").splitlines()]


def test_pms_20_order_guards_a_market_order_carries_its_stop_and_size(rig):
    rig.x.submit(wish(), 0.005, T)
    q = rig.t.sent[0]
    assert (q["action"], q["symbol"], q["sl"], q["magic"]) == (1, "EURUSD", 1.0950, MAGIC)
    assert q["volume"] == 0.93  # 500 USD over 510 points and the slippage allowed on top
    assert q["deviation"] == 25
    assert q["tp"] == pytest.approx(1.1103)
    assert len(rig.t.pos) == 1


def test_sec_1_an_account_that_stops_being_demo_gets_no_order_of_any_kind(rig):
    rig.x.submit(wish(), 0.005, T)
    rig.t.mode = 2
    rig.x.submit(wish(symbol="USDJPY"), 0.005, T)
    rig.x.close_all(T)
    assert len(rig.t.sent) == 1
    assert "demo" in events(rig)[-1]["reason"]


@pytest.mark.parametrize("change, why", [
    (lambda r: setattr(r.news, "reason", "gần tin mạnh"), "tin"),
    (lambda r: r.brakes.update(T + 1, 97_000.0), "ngày"),
    (lambda r: (r.folder / "STOP").touch(), "STOP"),
    (lambda r: setattr(r.t, "bid", 1.0940), "giá"),
])
def test_pms_20_order_guards_refusals_are_recorded(rig, change, why):
    change(rig)
    rig.x.submit(wish(), 0.005, T)
    assert not rig.t.sent
    last = events(rig)[-1]
    assert last["event"] == "refused" and why in last["reason"]


def test_pms_21_brakes_open_risk_counts_positions_and_resting_orders(rig):
    rig.x.submit(wish(), 0.009, T)
    rig.x.submit(wish(symbol="GBPUSD", limit=1.0990), 0.009, T)
    rig.x.submit(wish(symbol="AUDUSD"), 0.009, T)
    assert len(rig.t.sent) == 2
    assert "đang mở" in events(rig)[-1]["reason"]


def test_pms_23_idempotent_orders_the_same_signal_is_sent_once(rig):
    rig.x.submit(wish(), 0.005, T)
    rig.x.submit(wish(), 0.005, T)
    rig.make().submit(wish(), 0.005, T)
    assert len(rig.t.sent) == 1


def test_pms_23_idempotent_orders_lost_reply_then_restart(rig):
    rig.t.lose_reply = True
    rig.x.submit(wish(), 0.005, T)
    assert events(rig)[-1]["event"] == "unknown"
    again = rig.make()
    again.submit(wish(), 0.005, T)
    again.watch(T + 5, {})
    assert len(rig.t.sent) == 1 and len(rig.t.pos) == 1
    assert again.trades()[0]["state"] == "open"


def test_pms_23_idempotent_orders_killed_between_writing_and_sending(rig):
    """The intent is on disk but the order never left: it is given up, never sent late."""
    rig.x._note(event="intent", **rig.x._describe(wish(), 0.005, T))
    again = rig.make()
    again.submit(wish(), 0.005, T)
    again.watch(T + 200, {})
    assert not rig.t.sent
    assert again.trades()[0]["state"] == "lost"


def test_pms_23_closed_trade_is_read_back_in_r(rig):
    rig.x.submit(wish(), 0.005, T)
    p = rig.t.pos.pop()
    rig.t.close_deal(p, 1.1103)
    rig.x.watch(T + 600, {})
    done = rig.x.trades()[0]
    assert done["state"] == "closed"
    assert done["r"] == pytest.approx(2.0, abs=0.02)
    text = (rig.folder / "orders.jsonl").read_text("utf-8")
    assert "424242" not in text and "equity" not in text


def test_a_new_signal_replaces_the_resting_order_and_an_open_position_blocks_it(rig):
    rig.x.submit(wish(limit=1.0990, expires=T + 3000), 0.005, T)
    rig.x.submit(wish(limit=1.0980, expires=T + 3300), 0.005, T + 300)
    assert [p.price_open for p in rig.t.pend] == [1.0980]
    rig.t.fill(rig.t.pend[0].ticket)
    rig.x.submit(wish(), 0.005, T + 600)
    assert len(rig.t.pos) == 1 and not rig.t.pend


def test_resting_orders_leave_on_expiry_news_and_brakes(rig):
    for cause in ("expiry", "news", "brake"):
        rig.news.reason = None
        at = T + {"expiry": 0, "news": 6000, "brake": 12000}[cause]
        rig.x.submit(wish(limit=1.0990, expires=at + 3000), 0.005, at)
        assert len(rig.t.pend) == 1
        rig.x.watch(at + 10, {})
        assert len(rig.t.pend) == 1
        if cause == "news":
            rig.news.reason = "gần tin mạnh"
        if cause == "brake":
            rig.t.equity = 97_000.0
        rig.x.watch(at + (3000 if cause == "expiry" else 20), {})
        assert not rig.t.pend, cause


def test_positions_are_closed_when_their_time_is_up(rig):
    rig.x.submit(wish(max_hold=900), 0.005, T)
    rig.x.watch(T + 700, {"EURUSD": bars([1.1, 1.1])})
    assert rig.t.pos
    rig.x.watch(T + 901, {"EURUSD": bars([1.1, 1.1, 1.1])})
    assert not rig.t.pos
    rig.x.watch(T + 905, {})
    assert rig.x.trades()[0]["exit_reason"] == "hết thời gian giữ"
    evening = T + 11 * 3600 + 2400  # 21:40Z, 23:40 broker time
    rig.x.submit(wish(), 0.005, evening)
    rig.x.watch(evening + 200, {})
    assert rig.t.pos
    rig.x.watch(evening + 300, {})
    assert not rig.t.pos


def test_manual_positions_are_never_touched(rig):
    rig.t.pos.append(SimpleNamespace(ticket=7, identifier=7, type=0, volume=1.0, price_open=1.1, time=T, symbol="EURUSD",
                                     magic=0, comment="mine", sl=0.0, tp=0.0))
    rig.x.watch(T + 86400, {})
    rig.x.close_all(T)
    assert [p.ticket for p in rig.t.pos] == [7]


def test_pms_24_stop_file_cancels_resting_orders_and_keeps_positions(rig):
    rig.x.submit(wish(symbol="GBPUSD"), 0.005, T)
    rig.x.submit(wish(limit=1.0990, expires=T + 9000), 0.005, T)
    (rig.folder / "STOP").touch()
    rig.x.watch(T + 5, {})
    assert not rig.t.pend and len(rig.t.pos) == 1


def test_pms_24_stop_close_all(rig):
    rig.x.submit(wish(), 0.005, T)
    rig.x.submit(wish(symbol="GBPUSD", limit=1.0990, expires=T + 9000), 0.005, T)
    assert rig.x.close_all(T) == 0
    assert not rig.t.pos and not rig.t.pend
    assert (rig.folder / "STOP").exists()


def test_pms_19_signal_parity_moved_stops_follow_the_backtest():
    rng = np.random.default_rng(3)
    checked = 0
    for case in range(300):
        c = 1.1 + np.cumsum(rng.normal(0, 4e-4, 200))
        b = bars(c)
        b["high"], b["low"] = b.close + 5e-4 * rng.random(200), b.close - 5e-4 * rng.random(200)
        b["open"] = b[["high", "low"]].mean(axis=1)
        side = 1 if case % 2 else -1
        o = Orders.empty(200)
        o.side[5], o.stop[5], o.rr[5] = side, c[5] - side * 2e-3, 6.0
        rules = Rules(False, 10**9, [0.0, 1.0][case % 3 > 0], [0.0, 1.0, 2.0][case % 3])
        got = simulate(b, o, SimpleNamespace(commission=0.0, slip=0.0, swap_long=0.0, swap_short=0.0, triple=2), rules)
        if got.empty or got.reason[0] != "stop":
            continue
        t = got.iloc[0]
        level = live_stop(side, t.entry, t.stop, b.iloc[t.entry_i:t.exit_i], rules.breakeven, rules.trail, False)
        first = b.open[t.exit_i] + (0 if side > 0 else 1e-4)
        want = first if side * (first - level) < 0 and t.exit_i > t.entry_i else level
        assert t.exit == pytest.approx(want)
        checked += 1
    assert checked > 100


def test_sec_3_the_worst_allowed_fill_still_risks_at_most_one_percent(rig):
    order = Order("EURUSD", 1, 1.96, 1.1001, 1.0950)  # 999.6 USD at the quoted price
    with pytest.raises(Refused, match="1%"):
        rig.x.broker.place(order, 1.11, "k")
    rig.x.submit(wish(stop=1.0995), 0.01, T)  # a stop six spreads away
    q = rig.t.sent[-1]
    assert (q["price"] + q["deviation"] * 1e-5 - q["sl"]) * 1e5 * q["volume"] <= 1000


def test_pms_23_an_order_that_appears_late_is_looked_after(rig):
    rig.t.lose_reply = True
    rig.x.submit(wish(), 0.005, T)
    hidden, rig.t.pos = rig.t.pos, []
    rig.x.watch(T + 90, {})
    assert rig.x.trades()[0]["state"] == "lost"
    rig.t.pos = hidden
    rig.x.watch(T + 120, {})
    assert rig.x.trades()[0]["state"] == "open"
    rig.x.watch(T + 86400, {})
    assert not rig.t.pos  # closed at the end of its day like any other


def test_events_of_unknown_orders_do_not_spoil_the_journal(rig):
    rig.x.submit(wish(), 0.005, T)
    rig.x._note("moved", "pfcheck", T, problem="x")
    assert len(rig.make().trades()) == 1


def test_a_signal_that_comes_too_late_is_not_sent(rig):
    rig.x.submit(wish(), 0.005, T, T + 31)
    assert not rig.t.sent and "muộn" in rig.x.trades()[0]["reason"]


def test_pms_22_news_is_judged_by_the_clock_not_by_the_bar(rig):
    asked = []
    rig.news.refuse = lambda symbol, now: asked.append(now)
    rig.x.submit(wish(), 0.005, T, T + 20)
    assert asked == [T + 20]


def test_a_late_signal_leaves_the_resting_order_alone(rig):
    rig.x.submit(wish(limit=1.0990, expires=T + 9000), 0.005, T)
    assert len(rig.t.pend) == 1
    rig.x.submit(wish(limit=1.0980, expires=T + 9000), 0.005, T + 300, T + 400)
    assert len(rig.t.pend) == 1
