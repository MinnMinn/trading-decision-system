import json

import pytest
from worlds import World

from propfinder.ledger import Ledger, SealedError, Tampered
from propfinder.methods.library import GRAMMAR
from propfinder.pipeline import Pipeline, replay


@pytest.fixture
def path(tmp_path):
    return tmp_path / "ledger.jsonl"


def test_pms_8_ledger_survives_reopening_and_counts_trials(path):
    a = Ledger(path)
    a.add("trial", {"id": "x", "ok": True})
    a.add("trial", {"id": "y", "error": "broken"})  # a failed attempt is an attempt
    b = Ledger(path)
    assert b.trials == 2
    assert [r["data"]["id"] for r in b.records] == ["x", "y"]


@pytest.mark.parametrize("harm", ["edit", "drop_middle", "drop_last", "reorder"])
def test_pms_8_ledger_notices_any_change(path, harm):
    book = Ledger(path)
    for i in range(5):
        book.add("trial", {"id": str(i), "p": 0.5})
    lines = path.read_text("utf-8").splitlines()
    if harm == "edit":
        lines[2] = lines[2].replace("0.5", "0.01")
    elif harm == "drop_middle":
        del lines[2]
    elif harm == "drop_last":
        lines.pop()
    else:
        lines[1], lines[2] = lines[2], lines[1]
    path.write_text("\n".join(lines) + "\n", "utf-8")
    with pytest.raises(Tampered):
        Ledger(path)


def test_pms_8_ledger_half_written_line_is_dropped_after_a_crash(path):
    book = Ledger(path)
    book.add("trial", {"id": "a"})
    with open(path, "ab") as fh:
        fh.write(b'{"seq": 1, "kind": "tri')
    again = Ledger(path)
    assert again.trials == 1
    again.add("trial", {"id": "b"})
    assert Ledger(path).trials == 2


def test_pms_7_sealed_once(path):
    book = Ledger(path)
    first = book.open_sealed("m1", ["m1"])
    second = book.open_sealed("m2", ["m2"])
    assert 0 < second < first  # the error budget shrinks with every opening
    with pytest.raises(SealedError):
        book.open_sealed("m1", ["m1"])
    with pytest.raises(SealedError):
        Ledger(path).open_sealed("m1", ["m1"])
    assert [r["kind"] for r in Ledger(path).records] == ["sealed_open", "sealed_open", "sealed_refused",
                                                          "sealed_refused"]


def test_pms_9_reproducible(path, tmp_path):
    spec = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD", "GBPUSD"], "setup": {"block": "clock"},
                           "stop": {"kind": "atr"}, "target": {"kind": "rr"}})
    Pipeline(World(4, days=(200, 100, 100), edge=1e-4), Ledger(path), tmp_path).run(spec)
    record = json.loads(path.read_text("utf-8").splitlines()[0])
    assert record["data"]["metrics"]["trades"] > 50
    assert {"spec", "data_hash", "code", "costs", "seed"} <= set(record["data"])
    same = replay(record, World(4, days=(200, 100, 100), edge=1e-4))
    assert same.equal and same.metrics == record["data"]["metrics"]
    other = replay(record, World(5, days=(200, 100, 100), edge=1e-4))
    assert not other.equal and "dữ liệu" in other.reason
