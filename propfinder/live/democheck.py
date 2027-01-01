"""One smallest demo order, placed with its stop and closed at once: proof that the road to the broker works."""
import time

from .broker import Refused, Unclear
from .guards import Order

KEY = "pfcheck"
CANDIDATES = ("EURUSD", "BTCUSD")  # the second one also trades at weekends


def _wait(look, seconds=15):
    for _ in range(seconds * 2):
        got = look()
        if got:
            return got
        time.sleep(0.5)
    return None


def check(trader, say):
    """0 when an order with a stop was opened and closed. Uses the same last check as every other order."""
    broker = trader.broker
    reason = "đang có file STOP" if trader.stop_file.exists() else broker.ready()
    if reason:
        say(f"Không kiểm tra được: {reason}")
        return 1
    for symbol in CANDIDATES:
        try:
            bid, ask = broker.quote(symbol)
            stop = ask - max(20 * (ask - bid), 0.003 * ask)
            order = Order(symbol, 1, broker.spec(symbol)["volume_min"], ask, stop)
            broker.place(order, ask + 2 * (ask - stop), KEY)
            break
        except Unclear as e:
            say(f"{symbol}: chưa rõ lệnh đã tới sàn hay chưa ({e})")
            break
        except (Refused, RuntimeError) as e:
            say(f"{symbol}: {e}")
    else:
        return 1
    held = _wait(lambda: next((h for h in broker.positions() if h.key == KEY), None))
    if not held:
        say("Không thấy lệnh trong MT5.")
        return 1
    guarded = held.stop > 0
    say(f"Đã mở {held.symbol}, khối lượng {held.volume}, " + ("có stop trên sàn." if guarded else "KHÔNG có stop trên sàn!"))
    broker.close(held)
    done = _wait(lambda: broker.outcome(held.ticket))
    if not done:
        say("Lệnh chưa đóng được, hãy đóng trong MT5.")
        return 1
    deals = broker.t.history_deals_get(position=held.ticket) or ()
    spec = broker.spec(held.symbol)
    worth = held.price / spec["trade_tick_size"] * spec["trade_tick_value"] * held.volume
    say(f"Đã đóng. Hoa hồng thật: {-sum(d.commission + d.fee for d in deals) / worth:.7f} phần giá trị lệnh.")
    return 0 if guarded else 1
