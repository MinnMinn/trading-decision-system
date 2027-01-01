import numpy as np
import pandas as pd
import pytest
from patterns import companion, drawn, mirrored, walk
from test_methods_core import check_past_is_fixed, grid

from propfinder.costs import Costs
from propfinder.methods import classic
from propfinder.methods.context import Context
from propfinder.methods.library import GRAMMAR, STARTERS, orders, trades

FREE = Costs(0.0, 0.0, 0.0, 0.0, 2)
PICTURES = {
    "donchian": ([(100, 102, 99.9, 101.9)], {"n": 20}),
    "squeeze": ([(100, 100.05, 99.95, 100)] * 30 + [(100, 101.5, 99.9, 101.4)], {"n": 20, "quiet": 0.3}),
    "band_fade": ([(99.6, 99.7, 96.9, 97)], {"n": 20, "k": 2.0}),
    "inside_break": ([(100, 102, 98, 100), (100, 101, 99, 100.2), (100.2, 103, 100, 102.9)], {}),
}


@pytest.mark.parametrize("name", PICTURES)
@pytest.mark.parametrize("side", [1, -1])
def test_pms_4_no_lookahead_block_sees_its_picture(name, side):
    rows, params = PICTURES[name]
    block = classic.SETUPS[name]
    s = block.run(drawn(rows if side > 0 else mirrored(rows), quiet=200), **{k: v[0] for k, v in block.params.items()} | params)
    assert s.side[-1] == side
    assert (s.side[30:55] == 0).all()


def days(n, drift, seed=0):
    bars, _ = walk(288 * n, seed=seed, step=0.0002, fp=False)
    lift = np.exp(drift * np.arange(len(bars)))
    bars[["open", "high", "low", "close"]] *= lift[:, None]
    return Context(bars, "15m")


def clock(ctx, s):
    return set(ctx.minute[s.side != 0].tolist())


def test_pms_4_no_lookahead_session_blocks_act_at_their_hour():
    ctx = days(30, 1e-5)
    s = classic.SETUPS["clock"].run(ctx, hour=10, look=4, mode="follow")
    assert clock(ctx, s) == {600}
    assert (s.side > 0).sum() > 15  # a rising market is followed up
    fade = classic.SETUPS["clock"].run(ctx, hour=10, look=4, mode="fade")
    assert (fade.side == -s.side).all()
    orb = classic.SETUPS["opening_range"].run(ctx, session="london", minutes=60)
    assert min(clock(ctx, orb)) >= 4 * 60
    per_day = pd.Series(orb.side != 0).groupby(ctx.day).sum()
    assert per_day.max() == 1


def test_pms_4_no_lookahead_previous_day_breakout_needs_the_whole_previous_day():
    ctx = days(10, 3e-5)
    s = classic.SETUPS["day_break"].run(ctx, k=0.0)
    i = np.flatnonzero(s.side > 0)[0]
    before = ctx.day == ctx.day[i] - 1
    if before.any():
        assert ctx.c[i] > ctx.h[before].max()


@pytest.mark.parametrize("name, params", list(grid(classic.SETUPS)), ids=str)
def test_pms_4_no_lookahead(name, params):
    for tf in ("5m", "30m"):
        check_past_is_fixed(classic.SETUPS[name].run, tf, params)


@pytest.mark.parametrize("name, params", list(grid(classic.FILTERS)), ids=str)
def test_pms_4_no_lookahead_filters(name, params):
    bars, fp = walk(6000, seed=3)
    f = classic.FILTERS[name].run
    for cut in (2001, 5003):
        short = Context(bars.iloc[:cut].reset_index(drop=True), "15m", fp.iloc[:cut],
                        lambda c=cut: (companion(bars)()[0].iloc[:c], 1))
        for side in (1, -1):
            full = f(Context(bars, "15m", fp, companion(bars)), np.full(len(Context(bars, "15m")), side), **params)
            np.testing.assert_array_equal(full[:len(short)], f(short, np.full(len(short), side), **params))
    if name == "side":  # its answer is the side itself
        return
    both = [f(Context(bars, "15m", fp, companion(bars)), np.full(2000, s), **params) for s in (1, -1)]
    assert any(0 < x.sum() < 2000 for x in both)


def test_pms_4_no_lookahead_every_library_method_end_to_end():
    """Through stops, targets and the engine: trades closed before the cut do not depend on what follows."""
    bars, fp = walk(12_000, seed=11)
    cut = 9000
    early, early_fp = bars.iloc[:cut].reset_index(drop=True), fp.iloc[:cut].reset_index(drop=True)
    for spec in STARTERS:
        a = trades(spec, bars, FREE, fp, pair=companion(bars))
        b = trades(spec, early, FREE, early_fp, pair=lambda: (companion(bars)()[0].iloc[:cut], 1))
        a, b = a[a.exit_i < cut - 1], b[b.exit_i < cut - 1]
        pd.testing.assert_frame_equal(a, b)


def test_library_covers_every_family_and_style():
    families = {GRAMMAR.family(s) for s in STARTERS}
    assert families == {"ict", "wyckoff", "footprint", "trend", "breakout", "reversion", "session"}
    assert {s["exit"]["hold"] for s in STARTERS} >= {"1h", "day"}
    ids = [GRAMMAR.method_id(s) for s in STARTERS]
    assert len(set(ids)) == len(ids)
    assert all(GRAMMAR.normal(s) == s for s in STARTERS)


def test_orders_respect_stop_and_target_kinds():
    bars, _ = walk(5000, seed=2, fp=False)
    ctx = Context(bars, "15m")
    base = next(s for s in STARTERS if s["setup"]["block"] == "donchian")
    o = orders({**base, "stop": {"kind": "atr", "mult": 2.0}, "filters": []}, ctx)
    at = np.flatnonzero(o.side)
    i = np.searchsorted(ctx.last, at)
    assert np.allclose(np.abs(ctx.c[i] - o.stop[at]), 2 * ctx.atr[i])
    assert (at == ctx.last[i]).all()
