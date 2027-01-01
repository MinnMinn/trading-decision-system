"""ICT setups: fair value gap, liquidity sweep, sweep with structure shift, order block."""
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


def order_block(ctx, size, valid):
    """The last opposite candle before a displacement that breaks structure; entry on the return to its open."""
    swing_high, swing_low = swings(ctx)
    body, atr = ctx.c - ctx.o, shift(ctx.atr)
    before = shift(body)
    up = (body >= size * atr) & (before < 0) & (ctx.c > swing_high)
    down = (-body >= size * atr) & (before > 0) & (ctx.c < swing_low)
    low, high = np.fmin(shift(ctx.l), ctx.l), np.fmax(shift(ctx.h), ctx.h)
    return signal(up, down, low, high, shift(ctx.o), shift(ctx.o), highest(ctx.h, 50), lowest(ctx.l, 50), valid)


SETUPS = {
    "fvg": Block("ict", fvg, {"size": (1.0, 0.5, 1.5, 2.0), "entry": ("edge", "middle"), "valid": (12, 6, 24)}),
    "sweep": Block("ict", sweep, {"level": ("swing", "day", "asia"), "depth": (0.0, 0.1, 0.3)}),
    "sweep_shift": Block("ict", sweep_shift, {"level": ("swing", "day", "asia"), "size": (0.5, 1.0),
                                              "within": (6, 12, 24)}),
    "order_block": Block("ict", order_block, {"size": (1.0, 1.5, 2.0), "valid": (12, 24, 48)}),
}
