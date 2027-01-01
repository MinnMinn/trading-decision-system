"""ICT setups: fair value gap and its inversion, sweeps, order block and breaker, divergence between two symbols."""
import numpy as np

from ..grammar import Block
from .context import held, highest, lowest, shift, signal, since


def swings(ctx, k=3):
    """Last confirmed swing high and low: a pivot counts only after k later bars have closed."""
    mid_h, mid_l = shift(ctx.h, k), shift(ctx.l, k)
    return held(mid_h >= highest(ctx.h, 2 * k + 1), mid_h), held(mid_l <= lowest(ctx.l, 2 * k + 1), mid_l)


def levels(ctx, level):
    """(high, low) where resting orders are assumed: recent extreme, previous day, or the Asian range."""
    if level == "swing":
        return shift(highest(ctx.h, 40)), shift(lowest(ctx.l, 40))
    if level == "day":
        return ctx.from_higher("1d", lambda d: d.h), ctx.from_higher("1d", lambda d: d.l)
    return ctx.window(19 * 60, 2 * 60)[1:]  # 19:00 to 02:00 New York


def _gap(ctx, size):
    """Three-bar imbalance whose middle bar's body is at least `size` ATR. Returns masks and the gap's near edges."""
    o, c, atr = shift(ctx.o), shift(ctx.c), shift(ctx.atr)
    up = (ctx.l > shift(ctx.h, 2)) & (c - o >= size * atr)
    down = (ctx.h < shift(ctx.l, 2)) & (o - c >= size * atr)
    return up, down


def fvg(ctx, size, entry, valid):
    up, down = _gap(ctx, size)
    far_up, far_down = shift(ctx.h, 2), shift(ctx.l, 2)
    half = 0.5 if entry == "middle" else 0.0
    return signal(up, down, np.minimum(shift(ctx.l), shift(ctx.l, 2)), np.maximum(shift(ctx.h), shift(ctx.h, 2)),
                  ctx.l - half * (ctx.l - far_up), ctx.h + half * (far_down - ctx.h),
                  highest(ctx.h, 50), lowest(ctx.l, 50), valid)


def sweep(ctx, level, depth):
    """Price runs a level's stops, then closes back inside within the same bar."""
    top, bottom = levels(ctx, level)
    up = (ctx.l < bottom - depth * ctx.atr) & (ctx.c > bottom)
    down = (ctx.h > top + depth * ctx.atr) & (ctx.c < top)
    return signal(up, down, ctx.l, ctx.h, target_up=top, target_down=bottom)


def sweep_shift(ctx, level, size, within):
    """A sweep followed within a few bars by displacement through the last swing; entry on the gap it leaves."""
    s = sweep(ctx, level, 0.0)
    swing_high, swing_low = swings(ctx)
    up_gap, down_gap = _gap(ctx, size)
    up = up_gap & (since(s.side > 0) <= within) & (ctx.c > swing_high)
    down = down_gap & (since(s.side < 0) <= within) & (ctx.c < swing_low)
    return signal(up, down, held(s.side > 0, ctx.l), held(s.side < 0, ctx.h), ctx.l, ctx.h,
                  highest(ctx.h, 100), lowest(ctx.l, 100), 12)


def _blocks(ctx, size):
    """Displacement that breaks structure right after an opposite candle."""
    swing_high, swing_low = swings(ctx)
    body, atr = ctx.c - ctx.o, shift(ctx.atr)
    before = shift(body)
    up = (body >= size * atr) & (before < 0) & (ctx.c > swing_high)
    down = (-body >= size * atr) & (before > 0) & (ctx.c < swing_low)
    return up, down


def order_block(ctx, size, valid):
    """The last opposite candle before a displacement that breaks structure; entry on the return to its open."""
    up, down = _blocks(ctx, size)
    low, high = np.fmin(shift(ctx.l), ctx.l), np.fmax(shift(ctx.h), ctx.h)
    return signal(up, down, low, high, shift(ctx.o), shift(ctx.o), highest(ctx.h, 50), lowest(ctx.l, 50), valid)


def _failed(ctx, made_up, bottom, top, made_down, low, high, life, entry, valid):
    """A zone that should have held gives way: trade the break when price comes back to it.

    `bottom`..`top` is the zone of a long idea made at `made_up`, `low`..`high` that of a short idea. Only the first close
    beyond the newest zone counts, and only within `life` bars."""
    def broken(made, edge, sign):
        age, through = since(made), sign * (ctx.c - held(made, edge)) > 0
        before = np.concatenate([[10**6], since(through)[:-1] + 1])  # bars since an earlier close beyond
        return through & (age > 0) & (age <= life) & (before > age)

    down, up = broken(made_up, bottom, -1), broken(made_down, high, 1)
    bottom, top, low, high = held(made_up, bottom), held(made_up, top), held(made_down, low), held(made_down, high)
    half = 0.5 if entry == "middle" else 0.0
    return signal(up, down, np.fmin(low, ctx.l), np.fmax(top, ctx.h), high - half * (high - low),
                  bottom + half * (top - bottom), highest(ctx.h, 50), lowest(ctx.l, 50), valid)


def ifvg(ctx, size, entry, life, valid):
    """Inversion: a fair value gap that price closes through becomes a barrier from the other side."""
    up, down = _gap(ctx, size)
    return _failed(ctx, up, shift(ctx.h, 2), ctx.l, down, ctx.h, shift(ctx.l, 2), life, entry, valid)


def breaker(ctx, size, entry, life, valid):
    """An order block that had broken structure and then fails."""
    up, down = _blocks(ctx, size)
    low, high = shift(ctx.l), shift(ctx.h)
    return _failed(ctx, up, low, high, down, low, high, life, entry, valid)


def _diverges(ctx, n, took):
    """(at lows, at highs): in the last three bars one of the pair ran the stops of the last n bars, the other did not."""
    high, low = ctx.pair_range
    runs = [(lowest(x, 3) < shift(lowest(x, n), 3), lowest(x, 3) >= shift(lowest(x, n), 3)) for x in (ctx.l, low)]
    runs += [(highest(x, 3) > shift(highest(x, n), 3), highest(x, 3) <= shift(highest(x, n), 3)) for x in (ctx.h, high)]
    (own_low, own_held_low), (its_low, its_held_low), (own_high, own_held_high), (its_high, its_held_high) = runs
    if took == "self":
        return own_low & its_held_low, own_high & its_held_high
    return its_low & own_held_low, its_high & own_held_high


def smt(ctx, took, n):
    """Divergence between two symbols that move together, traded when price turns."""
    at_low, at_high = _diverges(ctx, n, took)
    return signal(at_low & (ctx.c > shift(ctx.h)), at_high & (ctx.c < shift(ctx.l)), lowest(ctx.l, 3), highest(ctx.h, 3),
                  target_up=highest(ctx.h, n), target_down=lowest(ctx.l, n))


def smt_filter(ctx, side, n, within):
    """Either of the pair refused a new extreme shortly before, in favour of this direction."""
    low, high = (np.logical_or(*x) for x in zip(_diverges(ctx, n, "self"), _diverges(ctx, n, "partner"), strict=True))
    return np.where(side > 0, since(low) <= within, since(high) <= within)


SETUPS = {
    "fvg": Block("ict", fvg, {"size": (1.0, 0.5, 1.5, 2.0), "entry": ("edge", "middle"), "valid": (12, 6, 24)}),
    "sweep": Block("ict", sweep, {"level": ("swing", "day", "asia"), "depth": (0.0, 0.1, 0.3)}),
    "sweep_shift": Block("ict", sweep_shift, {"level": ("swing", "day", "asia"), "size": (0.5, 1.0),
                                              "within": (6, 12, 24)}),
    "order_block": Block("ict", order_block, {"size": (1.0, 1.5, 2.0), "valid": (12, 24, 48)}),
    "ifvg": Block("ict", ifvg, {"size": (0.5, 0.3, 1.0), "entry": ("edge", "middle"), "life": (60, 24),
                                "valid": (12, 6, 24)}),
    "breaker": Block("ict", breaker, {"size": (1.0, 0.5, 1.5), "entry": ("edge", "middle"), "life": (60, 120),
                                      "valid": (12, 24, 48)}),
    "smt": Block("ict", smt, {"took": ("self", "partner"), "n": (40, 20, 100)}, "pair"),
}
FILTERS = {"smt": Block("filter", smt_filter, {"n": (40, 20, 100), "within": (6, 12, 24)}, "pair")}
