"""A method that compares two symbols reads both, and only both."""
import numpy as np
import pytest
from worlds import World

from propfinder.grammar import UNIVERSES, SpecError
from propfinder.instruments import INSTRUMENTS, PAIRS
from propfinder.live.paper import signals_now
from propfinder.methods.library import GRAMMAR
from propfinder.pipeline import discover, layer_trades
from propfinder.splits import split


def spec(symbol="EURUSD", **more):
    return GRAMMAR.normal({"tf": "15m", "universe": [symbol], "setup": {"block": "smt"}, "stop": {"kind": "atr"},
                           "target": {"kind": "rr"}} | more)


def test_partners_share_their_data_layers_and_every_searched_symbol_has_one():
    for a, (b, sign) in PAIRS.items():
        assert a != b and sign in (1, -1)
        assert split(a) == split(b) and INSTRUMENTS[a].kind == INSTRUMENTS[b].kind, (a, b)
    assert {s for groups in UNIVERSES.values() for g in groups for s in g} <= set(PAIRS)


def test_a_symbol_without_a_partner_is_refused():
    with pytest.raises(SpecError, match="partner"):
        spec("JP225")


def test_symbols_names_everything_a_method_reads():
    assert GRAMMAR.symbols(spec()) == ["EURUSD", "GBPUSD"]
    plain = spec(setup={"block": "fvg"})
    assert GRAMMAR.symbols(plain) == ["EURUSD"]
    assert GRAMMAR.symbols(plain | {"filters": [{"block": "smt", "n": 20}]}) == ["EURUSD", "GBPUSD"]


def test_a_trial_records_the_partners_prices_and_reads_none_past_the_layer():
    world = World(3, days=(60, 30, 30))
    data, t = discover(spec(), world)
    assert set(data["data_hash"]) == {"EURUSD", "GBPUSD"} and len(t) > 5
    asked = []
    series = world.series
    world.forget()
    world.series = lambda s, end: (asked.append((s, end)), series(s, end))[1]
    layer_trades(spec(), world, "discovery")
    assert {s for s, _ in asked} == {"EURUSD", "GBPUSD"}
    assert max(end for _, end in asked) == world.layers.discovery[1]


def test_pms_41_live_signals_equal_the_backtest_and_wait_for_the_partner():
    world = World(3, days=(60, 30, 30))
    s = spec()
    from propfinder.methods import library
    ctx = world.context("EURUSD", "15m", world.now)[1]
    o = library.orders(s, ctx)
    ts = world.series("EURUSD", world.now).bars.ts.to_numpy()
    at = [i for i in np.flatnonzero(o.side) if i > 40 * 288][0]
    now = int(ts[at]) + 300
    assert signals_now(world, s, now)[0].side == o.side[at]
    full = world._series["GBPUSD"]
    world._series["GBPUSD"] = full._replace(bars=full.bars[full.bars.ts != ts[at]].reset_index(drop=True))
    assert signals_now(world, s, now) == []


def test_a_method_without_enough_prices_is_a_trial_with_no_trades():
    world = World(3, days=(1, 1, 1))
    data, t = discover(spec(), world)
    assert data["metrics"]["trades"] == 0 and not data["passed"] and len(t) == 0
