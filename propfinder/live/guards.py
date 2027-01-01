"""The last check before an order leaves. It can only say no; nothing can switch it off."""
import math
from typing import NamedTuple

from ..instruments import EXECUTABLE

MAX_RISK = 0.01  # of equity, per order
SLACK = 0.05  # a market order may fill this share of its stop distance worse than quoted, and its size allows for it
_DEMO = 0  # MT5 ACCOUNT_TRADE_MODE_DEMO


class Order(NamedTuple):
    symbol: str  # canonical name
    side: int
    volume: float
    entry: float  # expected fill
    stop: float


def loss_at_stop(order, spec):
    """Money lost if the stop is hit, in account currency."""
    return abs(order.entry - order.stop) / spec["trade_tick_size"] * spec["trade_tick_value"] * order.volume


def worst_fill(order):
    """The order as it would be after the worst fill that a market order accepts."""
    return order._replace(entry=order.entry + SLACK * (order.entry - order.stop))


def refuse(order, account, spec):
    """Why this order must not be sent, or None."""
    if account is None or account.trade_mode != _DEMO:
        return "tài khoản không phải demo"
    if order.symbol not in EXECUTABLE:
        return f"{order.symbol} không có trong danh sách được duyệt"
    if order.side not in (1, -1) or not math.isfinite(order.entry) or order.entry <= 0:
        return "lệnh sai định dạng"
    if not math.isfinite(order.stop) or order.stop <= 0 or order.side * (order.entry - order.stop) <= 0:
        return "lệnh không có stop hợp lệ"
    if not spec["volume_min"] <= order.volume <= spec["volume_max"]:
        return "khối lượng ngoài giới hạn của sàn"
    if not loss_at_stop(order, spec) <= MAX_RISK * account.equity * (1 + 1e-9):
        return "rủi ro vượt 1% tài khoản"
    return None


def volume_for(risk, entry, stop, equity, spec):
    """Largest volume that loses at most `risk` of equity, rounded down; 0 when even the smallest lot is too much."""
    one_lot = loss_at_stop(Order("", 1, 1.0, entry, stop), spec)
    if not one_lot > 0:
        return 0.0
    step = spec["volume_step"]
    volume = math.floor(min(risk, MAX_RISK) * equity / one_lot / step + 1e-9) * step
    volume = round(min(volume, spec["volume_max"]), 8)
    return volume if volume >= spec["volume_min"] else 0.0
