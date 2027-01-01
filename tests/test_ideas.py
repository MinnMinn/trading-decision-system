import json
import time
from functools import partial

import pytest
from worlds import World

from propfinder import ideas
from propfinder.ideas import Ideas, ask, command, prompt
from propfinder.loop import Loop
from propfinder.methods.library import GRAMMAR

T = 1_800_000_000
SMALL = partial(World, 1, days=(120, 60, 60), symbols=("EURUSD", "GBPUSD", "XAUUSD", "XRPUSD"))


def idea(hour, **more):
    return {"why": "thử theo giờ", "spec": {"tf": "15m", "universe": ["EURUSD"],
                                            "setup": {"block": "clock", "hour": hour}, "stop": {"kind": "atr"},
                                            "target": {"kind": "rr"}, **more}}


@pytest.fixture
def loop(tmp_path):
    return Loop(SMALL, tmp_path, workers=1)


def settle(box, now):
    box.tick(now)
    for _ in range(100):
        if box.tick(now):
            return
        time.sleep(0.05)
    raise AssertionError("no answer arrived")


def test_pms_17_ideas_good_ones_are_queued_bad_ones_explained(loop, tmp_path):
    given = [idea(9), idea(9), {"why": "x", "spec": {"code": "import os"}}]
    box = Ideas(loop, tmp_path, lambda text: given)
    settle(box, T)
    assert [GRAMMAR.family(s) for s in loop.ideas] == ["session"]
    log = json.loads((tmp_path / "ideas.json").read_text("utf-8"))["log"]
    assert [x["accepted"] for x in log] == [True, False, False]
    assert "đã thử" in log[1]["reason"] and log[2]["reason"]


def test_pms_17_ideas_at_most_three_per_hour(loop, tmp_path):
    answers = [[idea(h) for h in (2, 3, 8, 9, 10)], [idea(h) for h in (14, 18)]]
    box = Ideas(loop, tmp_path, lambda text: answers.pop(0))
    settle(box, T)
    assert len(loop.ideas) == 3
    log = json.loads((tmp_path / "ideas.json").read_text("utf-8"))["log"]
    assert "mỗi giờ" in log[-1]["reason"]
    loop.ideas.clear()
    box = Ideas(loop, tmp_path, lambda text: answers.pop(0))  # a restart does not reset the hour
    loop.ideas.clear()
    box.tick(T + 3599)
    time.sleep(0.2)
    box.tick(T + 3599)
    assert not loop.ideas and len(answers) == 1
    settle(box, T + 3600)
    assert len(loop.ideas) == 2


def test_pms_17_ideas_waits_while_earlier_ones_are_queued(loop, tmp_path):
    asked = []
    box = Ideas(loop, tmp_path, lambda text: asked.append(text) or [])
    loop.propose(idea(9)["spec"])
    box.tick(T)
    time.sleep(0.1)
    assert not asked


def test_pms_17_ideas_survive_a_restart_and_count_as_trials(loop, tmp_path):
    settle(Ideas(loop, tmp_path, lambda text: [idea(9)]), T)
    again = Loop(SMALL, tmp_path, workers=1)
    Ideas(again, tmp_path, lambda text: [])
    assert len(again.ideas) == 1
    job = again.next_job()
    before = again.ledger.trials
    again.pipe.run(job)
    assert again.ledger.trials == before + 1


def test_pms_15_isolation_a_failing_claude_is_reported_once_and_retried_next_hour(loop, tmp_path):
    def broken(text):
        raise RuntimeError("no network")
    box = Ideas(loop, tmp_path, broken)
    settle(box, T)
    assert "no network" in loop.errors[-1]["text"] and len(loop.errors) == 1
    box.tick(T + 100)
    assert len(loop.errors) == 1


def test_sec_6_claude_gets_no_tool_and_no_project(monkeypatch, tmp_path):
    argv = command("claude")
    value = lambda flag: argv[argv.index(flag) + 1]  # noqa: E731
    assert value("--tools") == "" and "--strict-mcp-config" in argv and "--mcp-config" not in argv
    assert value("--setting-sources") == "" and "--safe-mode" in argv
    assert float(value("--max-budget-usd")) <= 0.20
    assert value("--model") == "claude-sonnet-5-5"
    assert not any("dangerously" in a or "allow" in a for a in argv)
    seen = {}

    def run(argv, **kw):
        seen.update(kw)
        out = {"is_error": False, "structured_output": {"ideas": [idea(9)]}}
        return type("R", (), {"returncode": 0, "stdout": json.dumps(out), "stderr": ""})

    monkeypatch.setattr(ideas.subprocess, "run", run)
    monkeypatch.setattr(ideas.shutil, "which", lambda n: "claude")
    assert ask("hello") == [idea(9)]
    assert "trading-decision-system" not in str(seen["cwd"]) and seen["timeout"] <= 600


def test_sec_6_the_prompt_holds_results_only(loop):
    loop.pipe.run(GRAMMAR.normal(idea(9)["spec"]))
    text = prompt(loop)
    assert "clock" in text and '"hour"' in text
    for private in ("D:\\", "C:\\", "/Users", "@gmail", "FTMO-Demo"):
        assert private not in text


def test_a_failed_call_says_why(monkeypatch):
    import subprocess

    import propfinder.ideas as ideas
    monkeypatch.setattr(ideas.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(ideas.subprocess, "run",
                        lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "Error: out of memory\n"))
    with pytest.raises(RuntimeError, match="mã 1.*out of memory"):
        ideas.ask("x")


def test_ideas_never_learn_how_methods_did_on_confirmation_data(loop):
    spec = GRAMMAR.normal(idea(9)["spec"])
    loop.pipe.run(spec)
    before = prompt(loop)
    loop.ledger.add("confirm", {"id": GRAMMAR.method_id(spec), "passed": False, "metrics": {}})
    assert prompt(loop) == before
