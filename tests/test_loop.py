import json
import subprocess
import sys
import time
from functools import partial
from pathlib import Path

import pytest
from worlds import World

from propfinder.files import write_json
from propfinder.ledger import Ledger
from propfinder.lock import AlreadyRunning, single_instance
from propfinder.loop import Loop
from propfinder.methods.library import GRAMMAR

SMALL = partial(World, 1, days=(120, 60, 60), symbols=("EURUSD", "GBPUSD", "XAUUSD", "XRPUSD"))


class Broken(World):
    def _load(self, symbol):
        if symbol == "GBPUSD":
            raise OSError("disk says no")
        return super()._load(symbol)


def spec(hour, symbol="EURUSD"):
    return GRAMMAR.normal({"tf": "15m", "universe": [symbol], "setup": {"block": "clock", "hour": hour},
                           "stop": {"kind": "atr"}, "target": {"kind": "rr"}})


def released(lock):
    """Windows frees the lock of a killed process a moment after the kill. One that lives on fails the test."""
    for left in range(300, -1, -1):
        try:
            with single_instance(lock):
                return
        except AlreadyRunning:
            if not left:
                raise
            time.sleep(0.1)


def test_pms_14_resume_after_a_kill(tmp_path):
    """Killed in full flight, twice: nothing recorded is lost and nothing runs twice."""
    code = f"""if __name__ == "__main__":
    import sys
    sys.path.insert(0, {str(Path(__file__).parent)!r})
    from test_loop import SMALL
    from propfinder.loop import Loop
    Loop(SMALL, {str(tmp_path)!r}, workers=2).run(300)
"""
    script = tmp_path / "go.py"
    script.write_text(code)
    counts = []
    for _ in range(2):
        proc = subprocess.Popen([sys.executable, str(script)])
        path, before = tmp_path / "ledger.jsonl", counts[-1] if counts else 0
        for _ in range(1200):
            if path.exists() and path.read_bytes().count(b'"kind": "trial"') >= before + 4:
                break
            time.sleep(0.1)
        proc.kill()
        proc.wait()
        released(tmp_path / "loop.lock")
        counts.append(Ledger(path).trials)
    assert counts[1] >= counts[0] + 4
    Loop(SMALL, tmp_path, workers=1).run(1)
    ids = [r["data"]["id"] for r in Ledger(path).of_kind("trial")]
    assert len(ids) == len(set(ids)) >= counts[1]


def test_pms_15_isolation_one_bad_symbol_does_not_stop_the_rest(tmp_path):
    todo = [spec(9), spec(9, "GBPUSD"), spec(10)]
    loop = Loop(partial(Broken, 1, days=(120, 60, 60)), tmp_path, workers=1, source=iter(todo))
    loop.run(120)
    got = {r["data"]["id"]: r["data"] for r in loop.ledger.of_kind("trial")}
    assert len(got) == 3
    assert "disk says no" in got[GRAMMAR.method_id(todo[1])]["error"]
    status = json.loads((tmp_path / "status.json").read_text("utf-8"))
    assert "disk says no" in status["errors"][-1]["text"]
    assert status["trials"] == 3


def test_pms_15_isolation_a_failing_chore_is_reported_and_others_run(tmp_path):
    ran = []
    loop = Loop(SMALL, tmp_path, workers=1, source=iter([spec(9)]),
                chores={"ideas": (0, lambda: 1 / 0), "books": (0, lambda: ran.append(1))})
    loop.run(60)
    assert ran
    assert any("ideas" in e["text"] and "ZeroDivisionError" in e["text"] for e in loop.errors)


def test_pms_16_single_instance(tmp_path):
    with single_instance(tmp_path / "loop.lock"), pytest.raises(AlreadyRunning):
        Loop(SMALL, tmp_path, workers=1).run(1)


def test_generated_methods_favour_the_three_core_families(tmp_path):
    loop = Loop(SMALL, tmp_path, workers=1)
    loop.starters = []
    families = [GRAMMAR.family(loop.next_job()) for _ in range(400)]
    share = sum(f in ("ict", "wyckoff", "footprint") for f in families) / 400
    assert 0.5 < share < 0.7
    assert len(set(families)) == 7


def test_write_json_is_never_half_written(tmp_path):
    p = tmp_path / "s.json"
    write_json(p, {"a": 1})
    write_json(p, {"a": "ĐẠT"})
    assert json.loads(p.read_text("utf-8")) == {"a": "ĐẠT"}
    assert [x.name for x in tmp_path.iterdir()] == ["s.json"]
