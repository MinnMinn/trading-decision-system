"""Turns a method's wish into at most one demo order, looks after it, and keeps a journal that survives crashes.

The intent is on disk before anything is sent. After a crash or a lost reply the terminal's own lists decide what
happened; a signal is never sent a second time.
"""
import hashlib
import json
import os
from pathlib import Path

from ..data.mt5 import to_server
from ..engine import FLAT_MINUTE, MIN_STOP_SPREADS
from .broker import Refused, Unclear
from .guards import Order, loss_at_stop, volume_for, worst_fill

GIVE_UP = 60  # seconds until an order that left no trace counts as never sent
LATE = 30  # seconds after its bar closed until a signal is too old to act on
_LIVE = {"intent", "unknown", "resting", "open"}


def live_stop(side, entry, stop, bars, breakeven, trail, from_limit):
    """Where the stop belongs after these closed bars, by the same rule as the backtest."""
    risk, best = side * (entry - stop), entry
    columns = (bars[c].to_numpy(dtype=float) for c in ("high", "low", "spread"))
    for k, (high, low, spread) in enumerate(zip(*columns, strict=True)):
        along = high if side > 0 else low + spread
        if k or not from_limit:
            best = max(best, along) if side > 0 else min(best, along)
        if breakeven > 0 and side * (best - entry) >= breakeven * risk:
            stop = side * max(side * stop, side * entry)
        if trail > 0:
            stop = side * max(side * stop, side * (best - side * trail * risk))
    return stop


def day_over(now, opened):
    """Day trades end 15 minutes before the broker's day does, and never live into the next one."""
    wall = to_server([opened, now])
    return wall[1] // 86400 > wall[0] // 86400 or wall[1] % 86400 // 60 >= FLAT_MINUTE


class Executor:
    def __init__(self, broker, brakes, calendar, folder):
        self.broker, self.brakes, self.calendar = broker, brakes, calendar
        self.path, self.stop_file = Path(folder) / "orders.jsonl", Path(folder) / "STOP"
        self.book = {}
        if self.path.exists():
            for line in self.path.read_text("utf-8").splitlines():
                try:
                    self._apply(json.loads(line))
                except ValueError:
                    continue  # half a line, written while the power went out
            if not self.path.read_bytes().endswith(b"\n"):
                with open(self.path, "ab") as fh:
                    fh.write(b"\n")

    # ---- journal ----
    def _apply(self, e):
        if e["key"] not in self.book and "decided" not in e:
            return  # about an order that no signal made, such as the one of demo-check
        r = self.book.setdefault(e["key"], {"state": "new"})
        r.update({k: v for k, v in e.items() if k != "event"})
        r["state"] = {"intent": "intent", "sent": "resting" if e.get("resting") else "open", "moved": r["state"],
                      "opened": "open"}.get(e["event"], e["event"])

    def _note(self, event, key, at, **more):
        e = {"event": event, "key": key, "at": int(at), **more}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        self._apply(e)

    def trades(self):
        """Every signal and what became of it, newest first."""
        return sorted(self.book.values(), key=lambda r: -r["decided"])

    def _describe(self, wish, risk, now):
        key = "pf" + hashlib.sha256(f"{wish.method}|{wish.symbol}|{now}".encode()).hexdigest()[:12]
        return {"key": key, "at": now, "decided": int(now), "method": wish.method, "symbol": wish.symbol,
                "side": wish.side, "stop": wish.stop, "risk": risk, "expires": wish.expires, "max_hold": wish.max_hold,
                "intraday": wish.intraday, "breakeven": wish.breakeven, "trail": wish.trail}

    # ---- opening ----
    def _open_risk(self, equity):
        total = 0.0
        for h in [*self.broker.positions(), *self.broker.resting()]:
            if h.side * (h.price - h.stop) > 0 or not h.stop:
                total += loss_at_stop(Order(h.symbol, h.side, h.volume, h.price, h.stop), self.broker.spec(h.symbol))
        unseen = sum(r["risk"] for r in self.book.values() if r["state"] in ("intent", "unknown"))
        return total / equity + unseen

    def _blocked(self, symbol, now, new_risk, open_risk):
        if self.stop_file.exists():
            return "đang có file STOP"
        return self.brakes.refuse(new_risk, open_risk) or self.calendar.refuse(symbol, now)

    def submit(self, wish, risk, now, clock=None):
        """Act on a signal decided at the bar that closed at `now`; `clock` is the time it is now."""
        clock = now if clock is None else clock
        d = self._describe(wish, risk, now)
        if d["key"] in self.book:
            return
        same = [r for r in self.book.values() if (r["method"], r["symbol"]) == (wish.method, wish.symbol)]
        try:
            for h in self.broker.resting():
                if h.key in {r["key"] for r in same}:  # the newer signal replaces the resting order
                    self.broker.cancel(h)
                    self._note("cancelled", h.key, now, reason="có tín hiệu mới hơn")
            if any(r["state"] in _LIVE for r in same):
                return
            if clock - now > LATE:
                raise Refused("tín hiệu đến muộn, giá đã cũ")
            order, target, limit = self._build(wish, risk, clock)
        except (Refused, Unclear, RuntimeError) as e:
            self._note("refused", reason=str(e)[:200], **d)
            return
        money = loss_at_stop(order, self.broker.spec(wish.symbol))
        self._note("intent", **d, entry=order.entry, target=target, volume=order.volume, money=money, limit=limit)
        try:
            ticket = self.broker.place(order, target, d["key"], limit, wish.expires)
            self._note("sent", d["key"], now, ticket=ticket, resting=limit)
        except Refused as e:
            self._note("refused", d["key"], now, reason=str(e)[:200])
        except Unclear as e:
            self._note("unknown", d["key"], now, reason=str(e)[:200])

    def _build(self, wish, risk, now):
        reason = self.broker.ready()
        if reason:
            raise Refused(reason)
        bid, ask = self.broker.quote(wish.symbol)
        side, entry = wish.side, ask if wish.side > 0 else bid
        limit = wish.limit is not None and side * (entry - wish.limit) > 0
        if limit:
            entry = wish.limit
        out = bid if side > 0 else ask
        if side * (out - wish.stop) <= 0 or side * (entry - wish.stop) < MIN_STOP_SPREADS * (ask - bid):
            raise Refused("giá đã quá gần hoặc vượt qua stop")
        target = wish.target if wish.target is not None else entry + wish.rr * (entry - wish.stop)
        if side * (target - entry) <= 0:
            raise Refused("giá đã vượt qua mục tiêu")
        equity, spec = self.broker.account().equity, self.broker.spec(wish.symbol)
        order = Order(wish.symbol, side, 0.0, entry, wish.stop)
        worst = order if limit else worst_fill(order)
        volume = volume_for(risk, worst.entry, wish.stop, equity, spec)
        if not volume:
            raise Refused("tài khoản quá nhỏ cho khối lượng tối thiểu")
        lose = loss_at_stop(worst._replace(volume=volume), spec) / equity
        reason = self._blocked(wish.symbol, now, lose, self._open_risk(equity))
        if reason:
            raise Refused(reason)
        return order._replace(volume=volume), target, limit

    # ---- looking after ----
    def watch(self, now, bars):
        """Call every few seconds. `bars` maps a symbol to its closed 5-minute bars."""
        account = self.broker.account()
        if account is not None and account.trade_mode == 0:
            self.brakes.update(now, account.equity)
        positions = {h.ticket: h for h in self.broker.positions()}
        resting = {h.ticket: h for h in self.broker.resting()}
        keys = {h.key: h.ticket for h in [*positions.values(), *resting.values()]}
        # One given up on may still turn up, and then needs the same care as any other.
        for r in [r for r in self.book.values() if r["state"] in _LIVE or r["state"] == "lost" and r["key"] in keys]:
            ticket = keys.get(r["key"], r.get("ticket"))
            if ticket in positions:
                if r["state"] != "open" or "opened" not in r:
                    h = positions[ticket]
                    self._note("opened", r["key"], now, ticket=ticket, entry=h.price,
                               opened=int(now if r["state"] == "resting" else r["decided"]))
                self._care(r, positions[ticket], now, bars.get(r["symbol"]))
            elif ticket in resting:
                if r["state"] != "resting":
                    self._note("sent", r["key"], now, ticket=ticket, resting=True)
                reason = ("hết hạn chờ" if now >= r["expires"] else
                          "hết ngày" if r["intraday"] and day_over(now, r["decided"]) else
                          self._blocked(r["symbol"], now, 0.0, 0.0))
                if reason:
                    self._try(r, now, "cancelled", reason, lambda t=ticket: self.broker.cancel(resting[t]))
            else:
                self._gone(r, ticket, now)

    def _try(self, r, now, event, reason, action):
        try:
            action()
        except (Refused, Unclear) as e:
            self._note("moved", r["key"], now, problem=str(e)[:200])  # the next look tries again
        else:
            if event:
                self._note(event, r["key"], now, reason=reason)

    def _gone(self, r, ticket, now):
        done = self.broker.outcome(ticket) if ticket else None
        if done:
            self._note("closed", r["key"], now, exit=done[0], r=round(done[1] / r["money"], 4), closed=int(now))
        elif r["state"] == "resting":
            self._note("cancelled", r["key"], now, reason="sàn đã bỏ lệnh chờ")
        elif r["state"] in ("intent", "unknown") and now - r["decided"] >= GIVE_UP:
            self._note("lost", r["key"], now, reason="không thấy dấu vết ở MT5, bỏ qua")

    def _care(self, r, held, now, bars):
        since = None if bars is None else bars[bars.ts >= r["opened"] // 300 * 300]
        if r["intraday"] and day_over(now, r["opened"]):
            reason = "hết ngày"
        elif r["max_hold"] and since is not None and len(since) >= r["max_hold"] // 300:
            reason = "hết thời gian giữ"
        else:
            if since is not None and len(since) and (r["breakeven"] or r["trail"]):
                level = live_stop(held.side, held.price, r["stop"], since, r["breakeven"], r["trail"], r["limit"])
                if held.side * (level - held.stop) > self.broker.spec(held.symbol)["point"]:
                    self._try(r, now, None, "", lambda: self.broker.move_stop(held, level, r["target"]))
            return
        self._try(r, now, None, "", lambda: self.broker.close(held))
        if r.get("exit_reason") != reason:
            self._note("moved", r["key"], now, exit_reason=reason)

    def close_all(self, now):
        """Stop everything this system owns. Returns how many orders and positions are left."""
        self.stop_file.parent.mkdir(parents=True, exist_ok=True)
        self.stop_file.touch()
        for h, act in [*((h, self.broker.cancel) for h in self.broker.resting()),
                       *((h, self.broker.close) for h in self.broker.positions())]:
            try:
                act(h)
            except (Refused, Unclear) as e:
                self._note("moved", h.key, now, problem=str(e)[:200], reason=str(e)[:200])
        return len(self.broker.resting()) + len(self.broker.positions())


def symbols_in_use(trades):
    return {r["symbol"] for r in trades if r["state"] in _LIVE}
