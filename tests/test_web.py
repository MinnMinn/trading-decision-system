import http.client
import json
import re
import threading
import time
from pathlib import Path

import pandas as pd
import pytest
from worlds import World

from propfinder import web
from propfinder.follow import follow_list
from propfinder.ledger import Ledger
from propfinder.methods.library import GRAMMAR, STARTERS
from propfinder.pipeline import Pipeline
from propfinder.web import words
from propfinder.web.document import combined
from propfinder.web.server import make_server
from propfinder.web.snapshot import research

WORLD = World(2, days=(60, 30, 30), edge=1e-4)
CHANCE = {"passed": 0.9, "failed": 0.02, "median_days": 40.0}
PLAN = {"program": "ftmo_2step", "risk": 0.005, "full": CHANCE, "half": CHANCE, "programs": {"ftmo_2step": CHANCE}}
METRICS = {"trades": 60, "win_rate": 0.5, "rr": 2.0, "expectancy": 0.3, "low": 0.1, "high": 0.5, "p": 0.001,
           "max_drawdown_r": 5.0, "per_week": 3.0, "sharpe": 1.5, "span_days": 30.0, "profit_factor": 2.0}


def spec(hour):
    return GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock", "hour": hour},
                           "stop": {"kind": "atr"}, "target": {"kind": "rr"}})


def stage(folder, *steps):
    """A pipeline whose ledger took method k as far as steps[k] says."""
    ledger = Ledger(folder / "ledger.jsonl")
    pipe = Pipeline(WORLD, ledger, folder)
    start = WORLD.layers.sealed[0]
    t = pd.DataFrame({"r": [2.0, -1.0] * 30, "entry_ts": [start + 86400 * k // 4 for k in range(60)], "side": 1,
                      "entry": 1.0, "stop": 0.99, "exit": 1.02, "mae": 0.5, "reason": "target", "symbol": "EURUSD"})
    t["exit_ts"] = t.entry_ts + 3600
    for k, step in enumerate(steps):
        s = spec((10, 2, 3, 4, 8)[k])
        id_ = GRAMMAR.method_id(s)
        ledger.add("trial", {"id": id_, "spec": s, "family": "session", "passed": step != "weak", "metrics": METRICS})
        pipe.known.add(id_)
        if step == "weak":
            continue
        pipe.specs[id_] = s
        pipe._save(id_, "discovery", t)
        good = step != "unconfirmed"
        ledger.add("confirm", {"id": id_, "passed": good, "metrics": METRICS, "alpha": 0.05,
                               **({"plan": PLAN} if good else {})})
        pipe._save(id_, "confirmation", t)
        if step in ("ĐẠT", "TRƯỢT"):
            ledger.open_sealed(id_, [id_])
            pipe._save(id_, "sealed", t)
            ledger.add("sealed_result", {"id": id_, "label": step, "reasons": [] if step == "ĐẠT" else ["pass 30%"],
                                         "metrics": METRICS, "programs": {"ftmo_2step": CHANCE}, "full": CHANCE,
                                         "half": CHANCE, "program": "ftmo_2step", "risk": 0.005, "members": [id_]})
    return pipe


def test_pms_29_labels_follow_the_evidence(tmp_path):
    stage(tmp_path, "weak", "unconfirmed", "confirmed", "TRƯỢT", "ĐẠT")
    got = research(stage_again(tmp_path))
    assert abs(got["made"] - time.time()) < 60  # the page redraws when this changes, so it must be exact
    by = {m["id"]: m for m in got["methods"]}
    ids = [GRAMMAR.method_id(spec(h)) for h in (10, 2, 3, 4, 8)]
    assert ids[0] not in by
    assert [by[i]["label"] for i in ids[1:]] == ["Trượt", "Ứng viên", "Trượt", "ĐẠT"]
    assert [m["label"] for m in got["methods"]].count("ĐẠT") == 1
    assert got["methods"][0]["id"] == ids[4]  # the best evidence comes first
    assert got["funnel"] == {"tried": 5, "discovery": 4, "confirm": 3, "sealed": 2, "passed": 1}
    for m in got["methods"]:
        assert all(layer["source"] == "Backtest" for layer in m["layers"])


def test_pms_29_labels_backtest_paper_and_demo_are_kept_apart(tmp_path):
    stage(tmp_path, "ĐẠT")
    write(tmp_path, "snapshot.json", research(stage_again(tmp_path)))
    write(tmp_path, "live.json", {"at": 1, "methods": {"m": {"label": "ĐẠT", "paper": [{"r": 1.0}], "open": []}},
                                  "demo": [{"key": "k", "state": "closed", "r": 1.0, "money": 512.5, "ticket": 99,
                                            "volume": 2.0}]})
    got = combined(tmp_path, 100)
    assert got["live"]["methods"]["m"]["source"] == "Lệnh giấy"
    assert got["live"]["demo"][0]["source"] == "Demo"


def stage_again(folder):
    return Pipeline(WORLD, Ledger(folder / "ledger.jsonl"), folder)


def write(folder, name, value):
    (folder / name).write_text(json.dumps(value), encoding="utf-8")


def test_sec_9_nothing_private_leaves(tmp_path):
    write(tmp_path, "status.json", {"at": 1, "errors": [
        {"at": 1, "text": r"OSError: C:\Users\somebody\x.npy and D:/Trading/y.json mail a.b@c.com"}]})
    write(tmp_path, "live.json", {"at": 1, "methods": {}, "demo": [
        {"key": "k", "state": "closed", "r": 1.0, "money": 512.5, "ticket": 9911, "volume": 2.0, "login": 424242}]})
    text = json.dumps(combined(tmp_path, 100))
    for private in ("Users", "somebody", "Trading", "@c.com", "512.5", "9911", "424242", "volume"):
        assert private not in text, private


def test_every_block_has_plain_words():
    assert set(words.SETUPS) == set(GRAMMAR.setups) and set(words.FILTERS) == set(GRAMMAR.filters)
    assert set(words.FAMILIES) == set(GRAMMAR.families)
    for s in STARTERS:
        name, text = words.describe(s)
        assert name and text.endswith(".")


@pytest.fixture
def server(tmp_path):
    write(tmp_path, "status.json", {"at": time.time(), "trials": 1, "errors": []})
    s = make_server(tmp_path, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield tmp_path, s.server_address
    s.shutdown()


def ask(address, path="/data.json", method="GET", host=None):
    c = http.client.HTTPConnection(*address, timeout=5)
    c.request(method, path, headers={"Host": host} if host else {})
    r = c.getresponse()
    return r.status, r.read(), r.headers


def test_pms_27_local_page_shows_new_results_within_ten_seconds(server):
    folder, address = server
    assert json.loads(ask(address)[1])["status"]["trials"] == 1
    write(folder, "status.json", {"at": time.time(), "trials": 2, "errors": []})
    got = json.loads(ask(address)[1])
    assert got["status"]["trials"] == 2 and got["lost"] is False
    page = ask(address, "/")[1].decode("utf-8")
    every = int(re.search(r"const POLL = (\d+)", page)[1])
    assert every <= 5000


def test_pms_27_local_page_says_when_the_loop_is_gone(server):
    folder, address = server
    for age, lost in ((299, False), (301, True)):
        write(folder, "status.json", {"at": time.time() - age, "trials": 2, "errors": []})
        assert json.loads(ask(address)[1])["lost"] is lost
    (folder / "status.json").unlink()
    assert json.loads(ask(address)[1])["lost"] is True
    assert "Mất tín hiệu" in ask(address, "/")[1].decode("utf-8")


def test_sec_7_the_page_is_for_this_machine_and_read_only(server):
    _, address = server
    assert address[0] == "127.0.0.1"
    assert ask(address, method="POST")[0] in (405, 501)
    assert ask(address, "/../ledger.jsonl")[0] == 404 and ask(address, "/status.json")[0] == 404
    assert ask(address, host="evil.example")[0] == 403  # a web page elsewhere must not read it by renaming its host
    assert "default-src 'none'" in ask(address, "/")[2]["Content-Security-Policy"]


def test_the_page_needs_nothing_from_outside():
    page = (Path(web.__file__).parent / "index.html").read_text("utf-8")
    assert not re.search(r"""(src|href)=["']https?:|@import|url\(https?""", page)


def test_follow_list_and_snapshot_agree(tmp_path):
    pipe = stage(tmp_path, "confirmed", "ĐẠT")
    assert {f["id"]: f["label"] for f in follow_list(pipe)} == {m["id"]: m["label"] for m in research(pipe)["methods"]}


def test_the_web_server_stays_small():
    import subprocess
    import sys
    code = "import sys, propfinder.web.server; print([m for m in ('numpy', 'pandas', 'numba') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip() == "[]"


def test_the_page_counts_steady_setups_apart_from_the_fund_label(tmp_path):
    pipe = stage(tmp_path, "weak", "unconfirmed", "confirmed")
    id_ = GRAMMAR.method_id(spec(3))
    pipe.ledger.open_sealed(id_, [id_], fund=False, steady=True)
    pipe._save(id_, "sealed", pipe.trades(id_, "confirmation"))
    pipe.ledger.add("sealed_result", {
        "id": id_, "label": "TRƯỢT", "reasons": ["x"], "metrics": METRICS, "programs": {"ftmo_2step": CHANCE}, "full": CHANCE,
        "half": CHANCE, "program": "ftmo_2step", "risk": 0.005, "members": [id_],
        "steady": {"passed": True, "reasons": [], "alpha": 0.03, "years": [[2024, 30, 4.0], [2025, 30, -1.0]]}})
    got = research(stage_again(tmp_path))
    assert (got["goal"]["found"], got["goal"]["need"]) == (1, 5)
    assert got["goal"]["setups"][0]["years"] == [[2024, 4.0], [2025, -1.0]]
    assert got["methods"][0]["label"] == "Ổn định" and not got["methods"][0]["reasons"]
    assert got["funnel"]["passed"] == 0  # not ĐẠT
    row = next(s for s in got["setups"] if s["name"] == words.SETUPS["clock"][0])
    assert row["tried"] == 3 and row["steady"] == 1
