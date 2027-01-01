"""Wyckoff setups: spring/upthrust, sign of strength with a retest, climax, effort without result."""
import numpy as np

from ..grammar import Block
from .context import highest, lowest, mean, shift, signal


def trading_range(ctx, n, width):
    """(inside a range, top, bottom) of the n bars before this one; a range is at most `width` ATR tall."""
    top, bottom = shift(highest(ctx.h, n)), shift(lowest(ctx.l, n))
    return top - bottom <= width * shift(ctx.atr), top, bottom


def relative_volume(ctx):
    return ctx.v / shift(mean(ctx.v, 50))


def spring(ctx, n, width, volume):
    """A break of the range that fails at once. `low` volume: no supply; `high`: supply absorbed."""
    ok, top, bottom = trading_range(ctx, n, width)
    rel = relative_volume(ctx)
    effort = {"any": True, "low": rel < 1.0, "high": rel > 1.5}[volume]
    return signal(ok & effort & (ctx.l < bottom) & (ctx.c > bottom), ok & effort & (ctx.h > top) & (ctx.c < top),
                  ctx.l, ctx.h, target_up=top, target_down=bottom)


def breakout_retest(ctx, n, width, valid):
    """A wide bar on high volume leaves the range; entry on the return to the broken edge."""
    ok, top, bottom = trading_range(ctx, n, width)
    strong = ok & (relative_volume(ctx) > 1.5) & (ctx.h - ctx.l > 1.2 * shift(ctx.atr))
    middle, size = (top + bottom) / 2, top - bottom
    return signal(strong & (ctx.c > top), strong & (ctx.c < bottom), middle, middle, top, bottom,
                  top + size, bottom - size, valid)


def climax(ctx, k, close):
    """A huge bar on huge volume after a run, closing well off its extreme."""
    span, atr = ctx.h - ctx.l, shift(ctx.atr)
    big = (span >= k * atr) & (relative_volume(ctx) > 2.0)
    place = (ctx.c - ctx.l) / np.where(span > 0, span, np.nan)
    return signal(big & (ctx.l <= lowest(ctx.l, 40)) & (place >= close),
                  big & (ctx.h >= highest(ctx.h, 40)) & (place <= 1 - close),
                  ctx.l, ctx.h, target_up=shift(mean(ctx.c, 40)), target_down=shift(mean(ctx.c, 40)))


def effort_result(ctx, k, n):
    """Heavy volume that moves price nowhere at the edge of the recent range."""
    span, atr = ctx.h - ctx.l, shift(ctx.atr)
    stuck = (relative_volume(ctx) >= k) & (span <= 1.0 * atr)
    top, bottom = highest(ctx.h, n), lowest(ctx.l, n)
    near = 0.5 * atr
    low, high = stuck & (ctx.l <= bottom + near), stuck & (ctx.h >= top - near)
    mid = (ctx.h + ctx.l) / 2
    return signal(low & (ctx.c >= mid), high & (ctx.c <= mid), bottom, top, target_up=top, target_down=bottom)


SETUPS = {
    "spring": Block("wyckoff", spring, {"n": (30, 20, 50, 80), "width": (6.0, 4.0, 8.0),
                                        "volume": ("any", "low", "high")}),
    "breakout_retest": Block("wyckoff", breakout_retest, {"n": (30, 20, 50, 80), "width": (6.0, 4.0, 8.0),
                                                          "valid": (12, 24)}),
    "climax": Block("wyckoff", climax, {"k": (2.5, 2.0, 3.5), "close": (0.5, 0.35, 0.65)}),
    "effort_result": Block("wyckoff", effort_result, {"k": (2.0, 1.5, 3.0), "n": (30, 20, 50)}),
}
