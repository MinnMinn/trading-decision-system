import json

import numpy as np
import pandas as pd
import pytest
from worlds import World

from propfinder.live.decay import MIN_LIVE, expectation, judge
from propfinder.live.paper import Paper, signals_now
from propfinder.methods.library import GRAMMAR, trades

SPEC = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock", "hour": 10},
                       "stop": {"kind": "atr"}, "target": {"kind": "rr"}})
RETEST = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "fvg"},
                         "stop": {"kind": "atr"}, "target": {"kind": "rr"}})


@pytest.fixture(scope="module")
def world():
    return World(2, days=(60, 30, 30), edge=1e-4)


@pytest.mark.parametrize("spec", [SPEC, RETEST])
def test_pms_19_signal_parity_paper_equals_backtest(world, tmp_path, spec):
    """Fed bar by bar in uneven steps, paper books exactly the trades of one backtest over the same prices."""
    start = world.layers.sealed[0]
    paper = Paper(world, tmp_path)
    paper.follow("m", [spec], start)
    for now in [*range(start, world.now, 7 * 3600 + 300), world.now]:
        paper.update(now)
    got = paper.closed("m")
    series = world.series("EURUSD", world.now)
    want = trades(spec, series.bars, series.costs, start=start)
    want = want[want.reason != "end"]
    assert len(got) == len(want) > 10
    for column in ("entry_ts", "exit_ts", "side", "entry", "stop", "exit", "r"):
        assert got[column].to_numpy() == pytest.approx(want[column].to_numpy()), column


def test_pms_19_signal_parity_live_signal_is_the_backtest_signal(world):
    """The order the live system would send at a bar's close is the one the backtest filled."""
    series = world.series("EURUSD", world.now)
    t = trades(SPEC, series.bars, series.costs, start=world.layers.sealed[0]).iloc[3]
    close = int(series.bars.ts[t.signal_i]) + 300
    s = signals_now(world, SPEC, close)
    assert [(x.symbol, x.side) for x in s] == [("EURUSD", t.side)]
    assert s[0].stop == pytest.approx(t.stop)
    assert signals_now(world, SPEC, close - 300) == []
    assert signals_now(world, SPEC, close + 900) == []  # an old signal is not acted on


def test_paper_survives_a_restart_and_does_not_start_in_the_past(world, tmp_path):
    start = world.layers.sealed[0] + 10 * 86400
    a = Paper(world, tmp_path)
    a.follow("m", [SPEC], start)
    a.update(start + 5 * 86400)
    b = Paper(world, tmp_path)
    b.follow("m", [SPEC], start + 99)  # already followed: the first start counts
    b.update(world.now)
    t = b.closed("m")
    assert t.entry_ts.min() >= start
    assert not t.duplicated(["symbol", "entry_ts"]).any()
    assert json.loads((tmp_path / "paper.json").read_text("utf-8"))["m"]["start"] == start


def reference(mean=0.3, n=500, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"r": np.where(rng.random(n) < (1 + mean) / 3, 2.0, -1.0)})


def test_pms_26_decay_stops_a_method_that_does_worse_than_written_down():
    e = expectation(reference(), seed=1)
    assert e["mean"] == pytest.approx(0.3, abs=0.15)
    losing = pd.DataFrame({"r": [-1.0] * 25})
    verdict = judge(losing, e)
    assert verdict and "tệ hơn" in verdict
    assert judge(losing.iloc[:MIN_LIVE - 1], e) is None  # too early to say


def test_pms_26_decay_leaves_a_normal_method_alone():
    e = expectation(reference(), seed=1)
    stopped = sum(any(judge(reference(0.3, 200, 50 + s).iloc[:k], e) for k in range(MIN_LIVE, 200, 10))
                  for s in range(100))
    assert stopped <= 10
    dead = sum(any(judge(reference(-0.25, 200, 50 + s).iloc[:k], e) for k in range(MIN_LIVE, 200, 10))
               for s in range(100))
    assert dead >= 85
