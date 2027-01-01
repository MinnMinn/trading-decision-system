"""The block catalogue, the starting methods, and the one path from a method description to trades."""
import numpy as np

from ..engine import NEVER, Orders, Rules, simulate
from ..grammar import Grammar
from . import classic, ict, orderflow, wyckoff
from .context import Context

GRAMMAR = Grammar({**ict.SETUPS, **wyckoff.SETUPS, **orderflow.SETUPS, **classic.SETUPS},
                  {**classic.FILTERS, **ict.FILTERS})
HOLD = {"1h": (True, 12), "3h": (True, 36), "day": (True, NEVER), "2d": (False, 576), "5d": (False, 1440)}
NARROWEST, WIDEST = 0.3, 12.0  # stop distance in ATR; outside this the setup has no usable stop


def orders(spec, ctx):
    """What the method wants at each 5-minute bar. Backtest, paper and demo all call this."""
    setup = dict(spec["setup"])
    s = GRAMMAR.setups[setup.pop("block")].run(ctx, **setup)
    side = s.side.copy()
    for f in spec["filters"]:
        f = dict(f)
        side = np.where(GRAMMAR.filters[f.pop("block")].run(ctx, side, **f), side, 0)
    entry = np.where(np.isnan(s.limit), ctx.c, s.limit)
    stop, target = spec["stop"], spec["target"]
    if stop["kind"] == "atr":
        at = entry - side * stop["mult"] * ctx.atr
    else:
        at = s.invalid - side * stop["pad"] * ctx.atr
    risk = side * (entry - at)
    good = (risk >= NARROWEST * ctx.atr) & (risk <= WIDEST * ctx.atr)
    price, rr = np.full(len(ctx), np.nan), np.full(len(ctx), np.nan)
    if target["kind"] == "rr":
        rr[:] = target["rr"]
    else:
        price = s.target
        good &= side * (price - entry) >= target["least"] * risk
    out = Orders.empty(len(ctx.bars))
    at_bar = ctx.last
    out.side[at_bar] = np.where(good, side, 0)
    for column, values in ((out.stop, at), (out.target, price), (out.rr, rr), (out.limit, s.limit)):
        column[at_bar] = values
    out.valid[at_bar] = s.valid * ctx.step // 300
    return out


def rules(spec):
    intraday, bars = HOLD[spec["exit"]["hold"]]
    return Rules(intraday, bars, spec["exit"]["breakeven"], spec["exit"]["trail"])


def trades(spec, bars, costs, footprint=None, ctx=None, start=None, pair=None):
    """Trades of one symbol. Orders before epoch `start` are warm-up only."""
    ctx = ctx or Context(bars, spec["tf"], footprint, pair)
    o = orders(spec, ctx)
    if start is not None:
        o.side[bars.ts.to_numpy() < start] = 0
    return simulate(bars, o, costs, rules(spec))


def _starters():
    """A hand-picked first round: every setup in its plain form, on the markets it is meant for."""
    fx = ["AUDUSD", "EURJPY", "EURUSD", "GBPJPY", "GBPUSD", "NZDUSD", "USDCAD", "USDCHF", "USDJPY"]
    coins = ["ADAUSD", "BNBUSD", "DOGEUSD", "LINKUSD", "LTCUSD", "XRPUSD"]
    groups = [fx, ["XAGUSD", "XAUUSD"], ["US30", "US500", "USTEC"], coins]
    shapes = [  # scalping, day trading, day trend
        {"tf": "5m", "stop": {"kind": "atr", "mult": 3.0}, "target": {"kind": "rr", "rr": 1.0}, "exit": {"hold": "1h"}},
        {"tf": "15m", "stop": {"kind": "structure", "pad": 0.5}, "target": {"kind": "rr", "rr": 2.0},
         "exit": {"hold": "day"}},
        {"tf": "30m", "stop": {"kind": "atr", "mult": 2.0}, "target": {"kind": "rr", "rr": 4.0},
         "exit": {"hold": "day"}, "filters": [{"block": "trend", "tf": "1d", "n": 20, "way": "with"}]},
    ]
    out = {}
    for name, block in GRAMMAR.setups.items():
        for universe in [coins] if block.needs == "aggressor" else groups:
            for shape in shapes:
                spec = GRAMMAR.normal({"universe": universe, "setup": {"block": name}, **shape})
                out[GRAMMAR.method_id(spec)] = spec
    return list(out.values())


STARTERS = _starters()
