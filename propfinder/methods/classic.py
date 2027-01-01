"""Trend, breakout, mean reversion and session setups, and the filters every family may use."""
import numpy as np

from ..grammar import Block
from .context import ema, highest, lowest, mean, rank, shift, signal, std


def _targets(ctx, k=3):
    return {"target_up": ctx.c + k * ctx.atr, "target_down": ctx.c - k * ctx.atr}


# ---- trend ----
def donchian(ctx, n):
    """Close beyond the extreme of the last n bars, having been inside on the bar before."""
    top, bottom = shift(highest(ctx.h, n)), shift(lowest(ctx.l, n))
    was = shift(ctx.c)
    return signal((ctx.c > top) & (was <= shift(top)), (ctx.c < bottom) & (was >= shift(bottom)),
                  lowest(ctx.l, max(n // 2, 2)), highest(ctx.h, max(n // 2, 2)), **_targets(ctx))


def pullback(ctx, fast, slow):
    """Averages aligned, price dips through the fast one and closes back over it."""
    a, b, was = ema(ctx.c, fast), ema(ctx.c, slow), shift(ctx.c)
    return signal((a > b) & (ctx.c > a) & (was < shift(a)), (a < b) & (ctx.c < a) & (was > shift(a)),
                  lowest(ctx.l, 10), highest(ctx.h, 10), target_up=highest(ctx.h, 50), target_down=lowest(ctx.l, 50))


def day_break(ctx, k):
    """First close beyond the previous day's range, widened by k of its height."""
    top, bottom = (ctx.from_higher("1d", f) for f in (lambda d: d.h, lambda d: d.l))
    pad = k * (top - bottom)
    return _first(ctx, ctx.c > top + pad, ctx.c < bottom - pad, (top + bottom) / 2, (top + bottom) / 2)


# ---- breakout ----
def _first(ctx, up, down, invalid_up, invalid_down):
    """Only the day's first bar that qualifies."""
    hit = up | down
    count = ctx.day_so_far(hit.astype(float), np.add)
    return signal(up & (count == 1), down & (count == 1), invalid_up, invalid_down, **_targets(ctx))


def squeeze(ctx, n, quiet):
    """Volatility has been unusually low; price leaves the band."""
    m, s = mean(ctx.c, n), std(ctx.c, n)
    calm = shift(rank(s, 100)) <= quiet
    return signal(calm & (ctx.c > shift(m + 2 * s)), calm & (ctx.c < shift(m - 2 * s)), m, m, **_targets(ctx))


def inside_break(ctx, size):
    """A bar inside its predecessor, then a close outside the larger one."""
    high, low = shift(ctx.h, 2), shift(ctx.l, 2)
    inside = (shift(ctx.h) < high) & (shift(ctx.l) > low) & (high - low >= size * shift(ctx.atr, 2))
    return signal(inside & (ctx.c > high), inside & (ctx.c < low), shift(ctx.l), shift(ctx.h), **_targets(ctx))


def open_drive(ctx, k):
    """Price has moved k of yesterday's range away from today's open."""
    size = ctx.from_higher("1d", lambda d: d.h - d.l)
    start = ctx.day_so_far(np.where(ctx._day_start, ctx.o, 0.0), np.add)
    return _first(ctx, ctx.c > start + k * size, ctx.c < start - k * size, start, start)


# ---- mean reversion ----
def band_fade(ctx, n, k):
    """Fade a close k deviations away from the average, back to the average."""
    m, s = shift(mean(ctx.c, n)), shift(std(ctx.c, n))
    return signal(ctx.c < m - k * s, ctx.c > m + k * s, ctx.l - ctx.atr, ctx.h + ctx.atr, target_up=m, target_down=m)


def rsi_fade(ctx, n, edge):
    """Short RSI at an extreme."""
    move = np.diff(ctx.c, prepend=ctx.c[:1])
    gain, loss = mean(np.maximum(move, 0), n), mean(np.maximum(-move, 0), n)
    rsi = 100 * gain / np.maximum(gain + loss, 1e-12)
    was = shift(rsi)
    m = mean(ctx.c, 20)
    return signal((rsi <= edge) & (was > edge), (rsi >= 100 - edge) & (was < 100 - edge),
                  ctx.l - ctx.atr, ctx.h + ctx.atr, target_up=m, target_down=m)


def vwap_fade(ctx, k):
    """Fade distance from the day's volume-weighted price."""
    vol = ctx.day_so_far(ctx.v, np.add)
    typical = (ctx.h + ctx.l + ctx.c) / 3
    vwap = ctx.day_so_far(typical * ctx.v, np.add) / np.maximum(vol, 1e-12)
    far = (ctx.c - vwap) / ctx.atr
    was = shift(far)
    return signal((far <= -k) & (was > -k), (far >= k) & (was < k), ctx.l - ctx.atr, ctx.h + ctx.atr,
                  target_up=vwap, target_down=vwap)


# ---- session (New York clock) ----
SESSIONS = {"asia": (19 * 60, 2 * 60), "london": (3 * 60, 8 * 60), "newyork": (8 * 60, 12 * 60),
            "cash": (9 * 60 + 30, 16 * 60), "late": (17 * 60, 22 * 60)}

# ICT killzones and macros, New York time: when the decision is made, not when its bar opened
_CLOCK = {"ny_am": ("08:30-11:00",), "london_open": ("02:00-05:00",), "ny_open": ("07:00-10:00",),
          "london_close": ("10:00-12:00",), "ny_lunch": ("12:00-13:00",), "ny_pm": ("13:30-16:00",),
          "power_hour": ("15:00-16:00",), "cbdr": ("14:00-20:00",), "asia_range": ("20:00-24:00",),
          "macro": ("02:33-03:00", "04:03-04:30", "08:50-09:10", "09:50-10:10", "10:50-11:10", "11:50-12:10",
                    "13:10-13:40", "15:15-15:45")}
KILLZONES = {name: [tuple(int(t[:2]) * 60 + int(t[3:]) for t in w.split("-")) for w in windows]
             for name, windows in _CLOCK.items()}


def in_windows(minute, name):
    """Whether each minute of the New York day lies in one of the windows of this name."""
    return np.any([(minute >= start) & (minute < end) for start, end in KILLZONES[name]], axis=0)


def opening_range(ctx, session, minutes):
    """First close outside the session's opening range, while the session lasts."""
    start, end = SESSIONS[session]
    _, top, bottom = ctx.window(start, (start + minutes) % 1440)
    live = ctx.window(start, end)[0]
    return _first(ctx, live & (ctx.c > top), live & (ctx.c < bottom), (top + bottom) / 2, (top + bottom) / 2)


def asia_break(ctx, mode):
    """London's first close outside the Asian range: join it, or bet on its failure."""
    _, top, bottom = ctx.window(*SESSIONS["asia"])
    live = ctx.window(*SESSIONS["london"])[0]
    up, down = live & (ctx.c > top), live & (ctx.c < bottom)
    mid = (top + bottom) / 2
    if mode == "follow":
        return _first(ctx, up, down, mid, mid)
    s = _first(ctx, down, up, ctx.l - ctx.atr, ctx.h + ctx.atr)
    return s._replace(target=np.where(s.side != 0, mid, np.nan))


def clock(ctx, hour, look, mode):
    """At a fixed New York hour, follow or fade the move of the last few hours."""
    bars = look * 3600 // ctx.step
    move = ctx.c - shift(ctx.c, bars)
    at = ctx.minute == hour * 60
    sign = 1 if mode == "follow" else -1
    return signal(at & (sign * move > 0), at & (sign * move < 0), ctx.c - 2 * ctx.atr, ctx.c + 2 * ctx.atr,
                  **_targets(ctx))


SETUPS = {
    "donchian": Block("trend", donchian, {"n": (50, 20, 100, 200)}),
    "pullback": Block("trend", pullback, {"fast": (20, 10), "slow": (50, 100, 200)}),
    "day_break": Block("trend", day_break, {"k": (0.0, 0.1, 0.25)}),
    "squeeze": Block("breakout", squeeze, {"n": (20, 40), "quiet": (0.2, 0.1, 0.3, 0.5)}),
    "inside_break": Block("breakout", inside_break, {"size": (1.0, 1.5)}),
    "open_drive": Block("breakout", open_drive, {"k": (0.5, 0.3, 0.7, 1.0)}),
    "band_fade": Block("reversion", band_fade, {"n": (20, 50, 100), "k": (2.0, 2.5, 3.0)}),
    "rsi_fade": Block("reversion", rsi_fade, {"n": (3, 2, 7, 14), "edge": (10, 5, 20, 30)}),
    "vwap_fade": Block("reversion", vwap_fade, {"k": (3.0, 2.0, 4.0, 6.0)}),
    "opening_range": Block("session", opening_range, {"session": ("london", "newyork", "cash"),
                                                      "minutes": (30, 15, 60)}),
    "asia_break": Block("session", asia_break, {"mode": ("follow", "fade")}),
    "clock": Block("session", clock, {"hour": (10, 2, 3, 4, 8, 9, 11, 12, 14, 18, 20), "look": (4, 1, 2, 8, 24),
                                      "mode": ("follow", "fade")}),
}


# ---- filters: may a trade in this direction be taken at this bar? ----
def trend_filter(ctx, side, tf, n, way):
    slope = ctx.from_higher(tf, lambda b: b.c - mean(b.c, n))
    return (side * slope > 0) if way == "with" else (side * slope < 0)


def session_filter(ctx, side, name):
    return ctx.window(*SESSIONS[name])[0]


def killzone_filter(ctx, side, name):
    return in_windows(ctx.minute, name)


def volatility_filter(ctx, side, state):
    level = ctx.from_higher("1h", lambda b: rank(b.atr, 120))
    return level > 0.6 if state == "high" else level < 0.4


def discount_filter(ctx, side, days):
    """ICT premium/discount: buy in the lower half of the recent daily range, sell in the upper half."""
    top, bottom = (ctx.from_higher("1d", f) for f in (lambda d: highest(d.h, days), lambda d: lowest(d.l, days)))
    return side * (ctx.c - (top + bottom) / 2) < 0


def side_filter(ctx, side, only):
    return side == (1 if only == "long" else -1)


def delta_filter(ctx, side, n):
    """Aggressive flow of the last n bars points the same way."""
    flow = np.cumsum(np.nan_to_num(ctx.buy - ctx.sell))
    return side * (flow - shift(flow, n)) > 0


FILTERS = {
    "trend": Block("filter", trend_filter, {"tf": ("4h", "1h", "1d"), "n": (20, 50), "way": ("with", "against")}),
    "session": Block("filter", session_filter, {"name": ("london", "newyork", "asia", "late", "cash")}),
    "killzone": Block("filter", killzone_filter, {"name": tuple(KILLZONES)}),
    "volatility": Block("filter", volatility_filter, {"state": ("high", "low")}),
    "discount": Block("filter", discount_filter, {"days": (5, 20)}),
    "side": Block("filter", side_filter, {"only": ("long", "short")}),
    "delta": Block("filter", delta_filter, {"n": (5, 20)}, "aggressor"),
}
