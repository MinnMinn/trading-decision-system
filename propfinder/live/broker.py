"""The only place that sends anything to MetaTrader 5. Each call checks again that the account is a demo."""
from typing import NamedTuple

from ..data.mt5 import SPEC_FIELDS, TerminalError, to_server
from ..instruments import INSTRUMENTS
from .guards import SLACK, Order, refuse, worst_fill

MAGIC = 770_077  # marks this system's orders; anything else in the account is left alone
_DONE = {10008, 10009, 10010}  # placed, done, done in part
_UNCLEAR = {10012, 10031}  # timeout, no connection: it may or may not have arrived
_NAMES = {i.mt5: s for s, i in INSTRUMENTS.items() if i.mt5}


class Refused(RuntimeError):
    """Nothing was sent, or the server said no."""


class Unclear(RuntimeError):
    """Sent without a reply. Only the terminal's own lists can tell what happened."""


class Held(NamedTuple):
    """One of our resting orders or open positions."""
    ticket: int
    key: str
    symbol: str
    side: int
    volume: float
    price: float
    stop: float


class Broker:
    def __init__(self, terminal):
        self.t = terminal

    def account(self):
        return self.t.account_info()

    def ready(self):
        """Why orders cannot be sent at all, or None."""
        info, account = self.t.terminal_info(), self.account()
        if info is None or not info.connected:
            return "MT5 mất kết nối"
        if account is None or account.trade_mode != 0:
            return "tài khoản không phải demo"
        if not info.trade_allowed:
            return "nút Algo Trading trong MT5 đang tắt"
        return None if account.trade_allowed else "tài khoản không cho giao dịch"

    def info(self, symbol):
        got = self.t.symbol_info(INSTRUMENTS[symbol].mt5)
        if got is None:
            raise TerminalError(f"{symbol}: không đọc được thông số")
        return got

    def spec(self, symbol):
        info = self.info(symbol)
        return {k: getattr(info, k) for k in SPEC_FIELDS}

    def quote(self, symbol):
        name = INSTRUMENTS[symbol].mt5
        self.t.symbol_select(name, True)
        tick = self.t.symbol_info_tick(name)
        if tick is None or not 0 < tick.bid <= tick.ask:
            raise TerminalError(f"{symbol}: không có giá")
        return tick.bid, tick.ask

    def _send(self, request):
        account = self.account()
        if account is None or account.trade_mode != 0:
            raise Refused("tài khoản không phải demo")
        try:
            got = self.t.order_send(request)
        except Exception as e:
            raise Unclear(str(e)) from e
        if got is None or got.retcode in _UNCLEAR:
            raise Unclear(f"không có trả lời: {self.t.last_error()}")
        if got.retcode not in _DONE:
            raise Refused(f"sàn từ chối ({got.retcode}): {got.comment}")
        return int(got.order)

    def place(self, order: Order, target, key, limit=False, expires=None):
        """Send an order with its stop attached. Returns the ticket."""
        spec = self.spec(order.symbol)
        reason = refuse(order if limit else worst_fill(order), self.account(), spec)
        if reason:
            raise Refused(reason)
        digits, t = self.info(order.symbol).digits, self.t
        request = {"symbol": INSTRUMENTS[order.symbol].mt5, "volume": order.volume, "price": round(order.entry, digits),
                   "sl": round(order.stop, digits), "tp": round(target, digits), "magic": MAGIC, "comment": key}
        if limit:
            request |= {"action": t.TRADE_ACTION_PENDING, "type_filling": t.ORDER_FILLING_RETURN,
                        "type": t.ORDER_TYPE_BUY_LIMIT if order.side > 0 else t.ORDER_TYPE_SELL_LIMIT,
                        "type_time": t.ORDER_TIME_SPECIFIED, "expiration": int(to_server([expires])[0])}
        else:
            slack = int(SLACK * abs(order.entry - order.stop) / spec["point"] + 1e-6)
            request |= {"action": t.TRADE_ACTION_DEAL, "type_filling": t.ORDER_FILLING_IOC, "deviation": slack,
                        "type": t.ORDER_TYPE_BUY if order.side > 0 else t.ORDER_TYPE_SELL,
                        "type_time": t.ORDER_TIME_GTC}
        return self._send(request)

    def cancel(self, held):
        self._send({"action": self.t.TRADE_ACTION_REMOVE, "order": held.ticket})

    def close(self, held):
        bid, ask = self.quote(held.symbol)
        buy = held.side < 0
        self._send({"action": self.t.TRADE_ACTION_DEAL, "position": held.ticket, "symbol": INSTRUMENTS[held.symbol].mt5,
                    "volume": held.volume, "type": self.t.ORDER_TYPE_BUY if buy else self.t.ORDER_TYPE_SELL,
                    "price": ask if buy else bid, "deviation": 50, "magic": MAGIC, "comment": held.key,
                    "type_time": self.t.ORDER_TIME_GTC, "type_filling": self.t.ORDER_FILLING_IOC})

    def move_stop(self, held, stop, target):
        digits = self.info(held.symbol).digits
        self._send({"action": self.t.TRADE_ACTION_SLTP, "position": held.ticket, "sl": round(stop, digits),
                    "tp": round(target, digits), "symbol": INSTRUMENTS[held.symbol].mt5, "magic": MAGIC})

    def _ours(self, rows, volume):
        if rows is None:  # an error, which must never look like an empty account
            raise TerminalError(f"không đọc được lệnh: {self.t.last_error()}")
        return [Held(r.ticket, r.comment, _NAMES[r.symbol], 1 if r.type % 2 == 0 else -1, getattr(r, volume),
                     r.price_open, r.sl) for r in rows if r.magic == MAGIC and r.symbol in _NAMES]

    def positions(self):
        return self._ours(self.t.positions_get(), "volume")

    def resting(self):
        return self._ours(self.t.orders_get(), "volume_current")

    def outcome(self, ticket):
        """(exit price, money won after costs) of a closed position, or None when it never opened or is still open."""
        deals = self.t.history_deals_get(position=ticket)
        if deals is None:
            raise TerminalError(f"không đọc được lịch sử: {self.t.last_error()}")
        out = [d for d in deals if d.entry == self.t.DEAL_ENTRY_OUT]
        if not out:
            return None
        return out[-1].price, sum(d.profit + d.commission + d.swap + d.fee for d in deals)
