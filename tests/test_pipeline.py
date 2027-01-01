import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from worlds import World

from propfinder.book import assemble
from propfinder.ledger import Ledger
from propfinder.methods.library import GRAMMAR
from propfinder.pipeline import Pipeline
from propfinder.workers import attempt, stream

FAMILIES = ("session", "ict", "wyckoff", "trend", "breakout", "reversion")


def search(job):
    """One complete search on one world. Repeated if this machine, which miscalculates at times, trips over it."""
    return attempt(lambda: search_once(job))


def search_once(job):
    """Returns the labels it handed out."""
    seed, edge, tries = job
    world = World(seed, edge=edge)
    rng = np.random.default_rng(seed)
    with TemporaryDirectory() as folder:
        pipe = Pipeline(world, Ledger(Path(folder) / "l.jsonl"), Path(folder))
        todo = [GRAMMAR.sample(rng, FAMILIES[i % len(FAMILIES)], ["forex"]) for i in range(tries)]
        todo += [{"tf": "15m", "setup": {"block": "clock", "hour": h}, "stop": {"kind": "atr"},
                  "target": {"kind": "rr", "rr": 2.0}} for h in (3, 8, 9, 10, 11)]
        for spec in todo:
            pipe.run(GRAMMAR.normal({**spec, "universe": ["EURUSD", "GBPUSD"]}))
        pipe.assemble_books()
        return [r["data"]["label"] for r in pipe.ledger.records if r["kind"] == "sealed_result"]


def many(jobs):
    supply, got = iter(jobs), {}
    for job, value, error in stream(search, lambda: next(supply, None), max(1, os.cpu_count() // 2 - 2)):
        if error:
            raise error
        got[job] = value
    assert len(got) == len(jobs)
    return list(got.values())


def test_pms_5_false_discovery():
    labels = many([(1000 + s, 0.0, 30) for s in range(60)])
    assert sum("ĐẠT" in run for run in labels) <= 3  # 5 %


def test_pms_6_power():
    labels = many([(s, 1e-4, 6) for s in range(25)])
    found = sum("ĐẠT" in run for run in labels)
    assert found >= 20, labels


def trades(seed, mean, n=400, days=400):
    rng = np.random.default_rng(seed)
    t = 1_650_000_000 + np.sort(rng.integers(0, days, n)) * 86400
    r = rng.normal(mean, 1, n).clip(-1, 3)
    return pd.DataFrame({"entry_ts": t, "exit_ts": t + 600, "r": r, "mae": np.clip(-r, 0.3, 1)})


def test_book_takes_independent_methods_and_skips_copies():
    a, b = trades(1, 0.2), trades(2, 0.2)
    copy = a.assign(r=a.r * 0.99)
    got = assemble({"a": a, "a2": copy, "b": b})
    assert "b" in got and len({"a", "a2"} & set(got)) == 1


def test_sealed_prices_are_read_only_after_a_passed_confirmation(tmp_path):
    early, late = [], []

    class Watched(World):
        def series(self, symbol, end):
            if end > self.layers.confirmation[1]:
                passed = [r for r in pipe.ledger.of_kind("confirm") if r["data"]["passed"]]
                (late if passed else early).append(end)
            return super().series(symbol, end)

    pipe = Pipeline(Watched(1, edge=2e-4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    pipe.run(GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock", "hour": 10},
                             "stop": {"kind": "atr"}, "target": {"kind": "rr"}}))
    assert late and not early  # the method got as far as sealed data, and not a moment sooner


class Glitchy(World):
    """A machine that sometimes miscalculates: some loads come back wrong, some crash."""

    def __init__(self, *a, bad=(), **k):
        super().__init__(*a, **k)
        self.bad, self.loads = bad, 0

    def _load(self, symbol):
        self.loads += 1
        got = super()._load(symbol)
        if self.loads in self.bad:
            if self.loads % 2:
                raise IndexError("index 2147483658 is out of bounds")
            return got._replace(bars=got.bars.assign(close=got.bars.close * 1.001))
        return got


def test_a_result_that_passes_is_never_taken_from_one_calculation(tmp_path):
    spec = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock"}, "stop": {"kind": "atr"},
                           "target": {"kind": "rr"}})
    results = []
    for i, bad in enumerate(((), (1,), (2,), (1, 2), (3, 4))):
        pipe = Pipeline(Glitchy(1, edge=2e-4, bad=bad), Ledger(tmp_path / f"{i}.jsonl"), tmp_path / str(i))
        pipe.run(spec)
        results.append([(r["kind"], r["data"].get("metrics"), r["data"].get("label")) for r in pipe.ledger.records])
    assert "sealed_result" in [k for k, _, _ in results[0]]
    assert all(r == results[0] for r in results[1:])


def test_a_method_that_always_crashes_is_reported(tmp_path):
    spec = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock"}, "stop": {"kind": "atr"},
                           "target": {"kind": "rr"}})
    pipe = Pipeline(Glitchy(1, bad=range(1, 99, 2)), Ledger(tmp_path / "l.jsonl"), tmp_path)
    pipe.market._load = lambda symbol: 1 / 0
    pipe.run(spec)
    assert "ZeroDivisionError" in pipe.ledger.records[0]["data"]["error"]
    assert pipe.ledger.trials == 1
