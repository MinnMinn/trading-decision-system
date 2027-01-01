"""A second trade calculator, written from the rules in plain Python and sharing no code with propfinder.engine."""
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")


def server_clock(ts):
    """Broker day: it ends at 17:00 New York. Returns (date ordinal, weekday Monday=0, minute of the broker day)."""
    ny = datetime.fromtimestamp(ts, UTC).astimezone(NY).replace(tzinfo=None)
    day = ny.date().toordinal() + (1 if ny.hour >= 17 else 0)
    return day, (day - 1) % 7, ((ny.hour - 17) % 24) * 60 + ny.minute


def day_over(bars, k):
    day, _, minute = server_clock(bars[k]["ts"])
    return minute >= 23 * 60 + 45 or (k > 0 and server_clock(bars[k - 1]["ts"])[0] != day)


def nights(before, after, triple):
    total = 0
    for day in range(server_clock(before)[0], server_clock(after)[0]):
        weekday = (day - 1) % 7
        total += 0 if weekday >= 5 else 3 if weekday == triple else 1
    return total


def trades(bars, orders, cost, intraday, max_hold, breakeven, trail, step=300):
    """bars: list of dicts. orders: {index: dict(side, stop, target|None, rr|None, limit|None, valid)}."""
    found, i = [], 0
    while i < len(bars) - 1:
        o = orders.get(i)
        if not o:
            i += 1
            continue
        filled = _enter(bars, i, o, cost, intraday, step, orders)
        if filled is None:
            i += 1
            continue
        j, price = filled
        up = o["side"] > 0
        risk = price - o["stop"] if up else o["stop"] - price
        target = o["target"] if o["target"] is not None else price + (o["rr"] * risk if up else -o["rr"] * risk)
        room = target - price if up else price - target
        if risk <= 0 or risk < 5 * bars[j]["spread"] or room <= 0:
            i += 1
            continue
        k, out, why, held, worst = _manage(bars, j, o, price, risk, target, cost, intraday, max_hold, breakeven, trail)
        gain = out - price if up else price - out
        gain -= cost["commission"] * price
        gain += held * (cost["swap_long"] if up else cost["swap_short"]) * price
        found.append({"entry_i": j, "exit_i": k, "r": gain / risk, "why": why, "mae": worst / risk})
        i = k
    return found


def _enter(bars, i, o, cost, intraday, step, orders):
    up = o["side"] > 0
    if o["limit"] is None:
        j = i + 1
        b = bars[j]
        late = b["ts"] - bars[i]["ts"] > 2 * step
        if late or (intraday and day_over(bars, j)):
            return None
        slip = cost["slip"] * b["spread"]
        return j, b["open"] + b["spread"] + slip if up else b["open"] - slip
    for j in range(i + 1, min(i + 1 + o["valid"], len(bars))):
        b = bars[j]
        if any(k in orders for k in range(i + 1, j)):
            return None  # cancelled when a newer order was given
        if intraday and day_over(bars, j):
            return None
        if up and b["low"] + b["spread"] < o["limit"]:
            return j, min(o["limit"], b["open"] + b["spread"])
        if not up and b["high"] > o["limit"]:
            return j, max(o["limit"], b["open"])
    return None


def _manage(bars, j, o, price, risk, target, cost, intraday, max_hold, breakeven, trail):
    up, stop, held, best, worst = o["side"] > 0, o["stop"], 0, price, 0.0
    for k in range(j, len(bars)):
        b = bars[k]
        add = 0 if up else b["spread"]  # a short is closed at the ask
        slip = cost["slip"] * b["spread"]
        first, high, low = b["open"] + add, b["high"] + add, b["low"] + add
        if k > j:
            held += nights(bars[k - 1]["ts"], b["ts"], cost["triple"])
            if (intraday and day_over(bars, k)) or k - j >= max_hold:
                out = first - slip if up else first + slip
                return k, out, "time", held, max(worst, price - first if up else first - price)
        if (low <= stop) if up else (high >= stop):
            gapped = k > j and ((first < stop) if up else (first > stop))
            level = first if gapped else stop
            return k, level - slip if up else level + slip, "stop", held, max(worst, price - level if up else level - price)
        worst = max(worst, price - low if up else high - price)
        allowed = k > j or o["limit"] is None  # inside the fill bar of a limit order the sequence is unknown
        if allowed and ((high >= target) if up else (low <= target)):
            return k, target, "target", held, worst
        best = max(best, high) if up else min(best, low)
        if k == j and o["limit"] is not None:
            best = price
        run = best - price if up else price - best
        if breakeven and run >= breakeven * risk:
            stop = max(stop, price) if up else min(stop, price)
        if trail:
            stop = max(stop, best - trail * risk) if up else min(stop, best + trail * risk)
    b = bars[-1]
    return len(bars) - 1, b["close"] + (0 if up else b["spread"]), "end", held, worst
