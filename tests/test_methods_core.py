import numpy as np
import pytest
from patterns import companion, drawn, mirrored, walk

from propfinder.footprint import NoAggressor
from propfinder.methods import ict, orderflow, wyckoff
from propfinder.methods.context import Context, NoPair

BLOCKS = {**ict.SETUPS, **wyckoff.SETUPS, **orderflow.SETUPS}

# name -> (rows after 60 quiet bars between 99.5 and 100.5, parameters); the last row is the signal bar, long.
PICTURES = {
    "fvg": ([(100, 103, 99.9, 102.8), (102.8, 104, 101.5, 103.5)], {"size": 1.0}),
    "sweep": ([(100, 100.2, 98.0, 100.1)], {"level": "swing"}),
    "sweep_shift": ([(100, 100.2, 98.0, 100.1), (100.1, 103, 100.0, 102.8), (102.8, 104, 101.5, 103.5)],
                    {"size": 1.0, "within": 12}),
    "order_block": ([(100.2, 100.3, 99.4, 99.6), (99.6, 103, 99.5, 102.8)], {"size": 1.0}),
    "ifvg": ([(100, 103, 99.9, 102.8), (102.8, 104, 101.5, 103.5), (103.5, 103.6, 99.9, 100.1)], {"size": 1.0}),
    "breaker": ([(100.2, 100.3, 99.4, 99.6), (99.6, 103, 99.5, 102.8), (102.8, 102.9, 98.8, 99.0)], {"size": 1.0}),
    "spring": ([(100, 100.2, 98.6, 99.9, 60)], {"n": 30, "volume": "low"}),
    "breakout_retest": ([(100, 103, 99.9, 102.8, 300)], {"n": 30}),
    "climax": ([(99, 99, 95, 98, 500)], {"k": 2.5}),
    "effort_result": ([(99.7, 99.8, 99.3, 99.6, 400)], {"k": 2.0}),
}


@pytest.mark.parametrize("name", PICTURES)
@pytest.mark.parametrize("side", [1, -1])
def test_pms_4_no_lookahead_block_sees_its_picture(name, side):
    rows, params = PICTURES[name]
    if name in ("ifvg", "breaker"):  # drawn is the long idea that fails, so the trade is the other way
        rows = mirrored(rows)
    ctx = drawn(rows if side > 0 else mirrored(rows))
    s = BLOCKS[name].run(ctx, **{k: v[0] for k, v in BLOCKS[name].params.items()} | params)
    assert s.side[-1] == side
    entry = ctx.c[-1] if np.isnan(s.limit[-1]) else s.limit[-1]
    assert side * (entry - s.invalid[-1]) > 0
    assert (s.side[20:55] == 0).all()  # a quiet market is not a picture


def fp_absorb(bars):
    low = bars.sell * 0.1
    low.iloc[-1] = bars.sell.iloc[-1] * 0.8
    return {"low_sell": low, "high_buy": bars.buy * 0.1}


def fp_stack(bars):
    s = np.zeros(len(bars))
    s[-1] = 4
    return {"stack_buy": s}


def fp_trapped(bars):
    low = bars.sell * 0.1
    low.iloc[-1] = bars.sell.iloc[-1] * 0.7
    return {"low_sell": low, "high_buy": bars.buy * 0.1, "poc": bars.low + 0.1}


@pytest.mark.parametrize("name, rows, fp", [
    ("absorption", [(99.8, 99.9, 99.0, 99.85, 300, 0.3)], fp_absorb),
    ("stacked", [(100, 102, 99.9, 101.9, 300, 0.8)], fp_stack),
    ("trapped", [(99.5, 100.6, 98.8, 100.4, 300, 0.5)], fp_trapped),
])
def test_pms_4_no_lookahead_footprint_block_sees_its_picture(name, rows, fp):
    ctx = drawn(rows, fp=fp)
    s = BLOCKS[name].run(ctx, **{k: v[0] for k, v in BLOCKS[name].params.items()})
    assert s.side[-1] == 1
    assert (s.side[20:55] == 0).all()


def test_pms_4_no_lookahead_delta_blocks():
    fall = [(100 - i, 100 - i + 0.1, 99 - i, 99 - i, 200, 0.1) for i in range(3)]
    back = [(97, 99, 97, 99, 100, 0.95), (99, 99, 98, 98.5, 100, 0.9), (98.5, 98.9, 98, 98, 100, 0.9)]
    lower_low = [(98, 98.1, 96.5, 97.2, 100, 0.8)]
    s = BLOCKS["delta_divergence"].run(drawn(fall + back + lower_low), n=20)
    assert s.side[-1] == 1  # a new low that buyers, not sellers, traded
    s = BLOCKS["delta_thrust"].run(drawn([(100, 102, 99.9, 101.9, 300, 0.95)]), z=2.0)
    assert s.side[-1] == 1


def test_footprint_blocks_refuse_data_without_a_side():
    ctx = drawn([(100, 102, 99.9, 101.9)])
    for name in ("absorption", "stacked", "trapped"):
        with pytest.raises(NoAggressor):
            BLOCKS[name].run(ctx, **{k: v[0] for k, v in BLOCKS[name].params.items()})


LOW = [(100, 100.1, 98.0, 98.5), (98.5, 100.4, 98.4, 100.3)]  # takes the lows, then turns up
SAME = [(100, 100.2, 99.6, 99.9), (99.9, 100.4, 99.8, 100.3)]  # does not take them


@pytest.mark.parametrize("took, own, pair, side", [
    ("self", LOW, SAME, 1), ("partner", SAME, LOW, 1), ("self", LOW, LOW, 0), ("self", SAME, SAME, 0),
    ("self", mirrored(LOW), mirrored(SAME), -1), ("partner", LOW, SAME, 0)])
def test_smt_needs_one_of_the_two_to_refuse_the_new_extreme(took, own, pair, side):
    s = BLOCKS["smt"].run(drawn(own, pair=drawn(pair)), took=took, n=20)
    assert s.side[-1] == side and (s.side[25:55] == 0).all()


def test_a_failed_zone_is_traded_once_and_not_after_it_grew_old():
    rows, params = PICTURES["ifvg"]
    more = mirrored([*rows, (100.1, 103.2, 100.0, 103.0), (103.0, 103.1, 99.9, 100.1)])
    s = BLOCKS["ifvg"].run(drawn(more), **{k: v[0] for k, v in BLOCKS["ifvg"].params.items()} | params)
    assert s.side[62] == 1 and s.side[64] == 0
    flat = [(103, 103.1, 102.9, 103)] * 70
    late = mirrored([*rows[:2], *flat, rows[2]])
    s = BLOCKS["ifvg"].run(drawn(late), **{k: v[0] for k, v in BLOCKS["ifvg"].params.items()} | params)
    assert s.side[-1] == 0


def test_smt_refuses_a_missing_partner_and_never_guesses_a_missing_bar():
    with pytest.raises(NoPair):
        BLOCKS["smt"].run(drawn(LOW), took="self", n=20)
    pair = drawn(SAME)
    pair.bars = pair.bars.iloc[:-1]  # the partner's newest bar has not arrived
    assert (BLOCKS["smt"].run(drawn(LOW, pair=pair), took="self", n=20).side == 0).all()


def test_an_inverse_partner_is_read_upside_down():
    pair = drawn(mirrored(SAME))
    ctx = drawn(LOW)
    ctx.pair = lambda: (pair.bars, -1)
    assert BLOCKS["smt"].run(ctx, took="self", n=20).side[-1] == 1


def grid(blocks):
    for name, b in blocks.items():
        first = {k: v[0] for k, v in b.params.items()}
        yield name, first
        for k, values in b.params.items():
            for v in values[1:]:
                yield name, {**first, k: v}


def check_past_is_fixed(run, tf, params):
    """Replacing everything after a cut, or removing it, leaves every earlier signal as it was."""
    bars, fp = walk(6000, seed=3)
    other, other_fp = walk(6000, seed=99)
    for cut in (2000, 4001, 5003):
        mixed = bars.copy()
        mixed_fp = fp.copy()
        scale = bars.close[cut - 1] / other.close[cut - 1]
        mixed.iloc[cut:] = other.iloc[cut:]
        mixed.loc[cut:, ["open", "high", "low", "close"]] *= scale * 1.02
        mixed_fp.iloc[cut:] = other_fp.iloc[cut:]
        early = bars.iloc[:cut].reset_index(drop=True)
        pair, late_pair = companion(bars)()[0], companion(mixed, 8)()[0]
        late_pair.iloc[:cut] = pair.iloc[:cut]
        full, changed, short = (run(Context(b, tf, f, lambda p=p: (p, 1)), **params) for b, f, p in (
            (bars, fp, pair), (mixed, mixed_fp, late_pair), (early, fp.iloc[:cut], pair.iloc[:cut])))
        known = Context(bars.iloc[:cut].reset_index(drop=True), tf)
        n = len(known)
        for a, b, c in zip(full[:4], changed[:4], short[:4], strict=True):
            np.testing.assert_array_equal(a[:n], b[:n])
            np.testing.assert_array_equal(a[:n], c)


@pytest.mark.parametrize("name, params", list(grid(BLOCKS)), ids=str)
def test_pms_4_no_lookahead(name, params):
    for tf in ("5m", "30m"):
        check_past_is_fixed(BLOCKS[name].run, tf, params)


def test_pms_4_no_lookahead_every_block_fires_on_ordinary_prices():
    bars, fp = walk(40_000, seed=5)
    ctx = Context(bars, "5m", fp, companion(bars))
    for name, b in BLOCKS.items():
        s = b.run(ctx, **{k: v[0] for k, v in b.params.items()})
        assert (s.side != 0).sum() >= 10, name
        assert np.isfinite(s.invalid[s.side != 0]).all(), name
