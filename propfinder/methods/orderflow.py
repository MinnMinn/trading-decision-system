"""Footprint and delta setups. They need trades with a real aggressor, which only the exchange data has."""
import numpy as np

from ..grammar import Block
from .context import highest, lowest, mean, shift, signal, std


def absorption(ctx, share, z):
    """Aggressive sellers hit the bottom of the bar with size and price closes away from them."""
    low_sell, high_buy = ctx.fp("low_sell"), ctx.fp("high_buy")
    sell, buy = np.maximum(ctx.sell, 1e-12), np.maximum(ctx.buy, 1e-12)
    heavy = ctx.v > shift(mean(ctx.v, 50)) + z * shift(std(ctx.v, 50))
    mid = (ctx.h + ctx.l) / 2
    return signal(heavy & (low_sell / sell >= share) & (ctx.c > mid) & (ctx.l <= lowest(ctx.l, 20)),
                  heavy & (high_buy / buy >= share) & (ctx.c < mid) & (ctx.h >= highest(ctx.h, 20)), ctx.l, ctx.h,
                  target_up=highest(ctx.h, 30), target_down=lowest(ctx.l, 30))


def stacked(ctx, levels, entry):
    """Several price levels in a row where one side overwhelms the other; join it, at once or on a pullback."""
    up, down = ctx.fp("stack_buy") >= levels, ctx.fp("stack_sell") >= levels
    mid = (ctx.h + ctx.l) / 2
    limit = None if entry == "market" else mid
    # Without the limit order both directions trade at the close.
    return signal(up & (ctx.c > ctx.o), down & (ctx.c < ctx.o), ctx.l, ctx.h, limit, limit,
                  ctx.c + 3 * ctx.atr, ctx.c - 3 * ctx.atr, 6)


def trapped(ctx, share):
    """Sellers pile in at the low, most volume sits there, and the bar closes above all of it."""
    low_sell, high_buy, poc = ctx.fp("low_sell"), ctx.fp("high_buy"), _poc(ctx)
    span = ctx.h - ctx.l
    sell, buy = np.maximum(ctx.sell, 1e-12), np.maximum(ctx.buy, 1e-12)
    return signal((low_sell / sell >= share) & (poc < ctx.l + 0.35 * span) & (ctx.c > ctx.l + 0.7 * span) & _big(ctx),
                  (high_buy / buy >= share) & (poc > ctx.h - 0.35 * span) & (ctx.c < ctx.h - 0.7 * span) & _big(ctx),
                  ctx.l, ctx.h, target_up=highest(ctx.h, 30), target_down=lowest(ctx.l, 30))


def _big(ctx):
    return ctx.h - ctx.l > shift(ctx.atr)


def _poc(ctx):
    """Point of control of the heaviest 5-minute bar inside each bar."""
    traded = (ctx.footprint["buy"] + ctx.footprint["sell"]).to_numpy(dtype=float)
    poc = ctx.footprint["poc"].to_numpy(dtype=float)
    start = np.concatenate([[0], ctx.last[:-1] + 1])
    heaviest = np.maximum.reduceat(np.nan_to_num(traded[: ctx.last[-1] + 1]), start)
    group = np.repeat(np.arange(len(start)), np.diff(np.append(start, ctx.last[-1] + 1)))
    hit = np.nan_to_num(traded[: len(group)]) == heaviest[group]
    out = np.full(len(start), np.nan)
    out[group[hit]] = poc[: len(group)][hit]
    return out


def delta_divergence(ctx, n):
    """A new price extreme that cumulative delta does not confirm."""
    flow = np.cumsum(np.nan_to_num(ctx.buy - ctx.sell))
    low_before, high_before = shift(lowest(ctx.l, n)), shift(highest(ctx.h, n))
    # Delta over the last n bars: selling pressure is gone if it is no longer negative at the new low.
    pressure = (flow - shift(flow, n // 4)) / np.maximum(shift(mean(ctx.v, n)) * (n // 4), 1e-12)
    return signal((ctx.l < low_before) & (pressure > 0), (ctx.h > high_before) & (pressure < 0), ctx.l, ctx.h,
                  target_up=high_before, target_down=low_before)


def delta_thrust(ctx, z):
    """One-sided aggression far beyond normal, closing at its extreme; follow it."""
    delta = ctx.buy - ctx.sell
    score = (delta - shift(mean(delta, 50))) / np.maximum(shift(std(delta, 50)), 1e-12)
    span = ctx.h - ctx.l
    return signal((score >= z) & (ctx.c > ctx.h - 0.25 * span), (score <= -z) & (ctx.c < ctx.l + 0.25 * span),
                  ctx.l, ctx.h, target_up=ctx.c + 3 * ctx.atr, target_down=ctx.c - 3 * ctx.atr)


INSIDE_BARS = {"absorption", "stacked", "trapped"}  # need the trades at each price, which are published a day later

SETUPS = {
    "absorption": Block("footprint", absorption, {"share": (0.5, 0.4, 0.6), "z": (1.0, 0.0, 2.0)}, "aggressor"),
    "stacked": Block("footprint", stacked, {"levels": (4, 3, 5), "entry": ("market", "pullback")}, "aggressor"),
    "trapped": Block("footprint", trapped, {"share": (0.5, 0.4, 0.6)}, "aggressor"),
    "delta_divergence": Block("footprint", delta_divergence, {"n": (20, 40, 80)}, "aggressor"),
    "delta_thrust": Block("footprint", delta_thrust, {"z": (2.0, 3.0, 4.0)}, "aggressor"),
}
