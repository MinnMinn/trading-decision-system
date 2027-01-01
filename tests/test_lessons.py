"""Trading hours, and learning from trials that lost."""
import numpy as np
import pandas as pd
import pytest
from worlds import World

from propfinder import lessons
from propfinder.ideas import prompt
from propfinder.ledger import Ledger
from propfinder.loop import Loop
from propfinder.methods.classic import in_windows
from propfinder.methods.library import GRAMMAR
from propfinder.pipeline import Pipeline


def spec(**more):
    return GRAMMAR.normal({"tf": "5m", "universe": ["US30"], "setup": {"block": "open_drive"}, "stop": {"kind": "atr"},
                           "target": {"kind": "rr"}} | more)


@pytest.mark.parametrize("name, clock, inside", [
    ("ny_am", "08:30", True), ("ny_am", "08:25", False), ("ny_am", "10:55", True), ("ny_am", "11:00", False),
    ("asia_range", "20:00", True), ("asia_range", "23:55", True), ("asia_range", "00:00", False),
    ("macro", "09:50", True), ("macro", "10:05", True), ("macro", "10:10", False), ("macro", "09:30", False),
    ("macro", "15:30", True), ("london_open", "02:00", True), ("london_open", "05:00", False)])
def test_pms_39_killzones_follow_the_new_york_clock(name, clock, inside):
    h, m = clock.split(":")
    assert bool(in_windows(np.array([int(h) * 60 + int(m)]), name)[0]) is inside


def trades(clock, n, r, side=1, day="2020-07-01"):
    first = pd.Timestamp(f"{day} {clock}", tz="America/New_York")
    at = [int((first + pd.DateOffset(days=k)).timestamp()) for k in range(n)]
    return pd.DataFrame({"entry_ts": at, "r": r, "side": side})


@pytest.mark.parametrize("day", ["2020-07-01", "2020-12-01"])  # summer and winter time
def test_a_review_shows_where_the_money_was_lost(day):
    t = pd.concat([trades("09:55", 20, 0.5, day=day), trades("12:15", 30, -1.0, -1, day)], ignore_index=True)
    got = lessons.review(t)
    assert got["killzone"]["ny_am"] == [20, 10.0] and got["killzone"]["macro"] == [20, 10.0]
    assert got["killzone"]["ny_lunch"] == [30, -30.0] and got["killzone"]["asia_range"] == [0, 0.0]
    assert got["side"] == {"long": [20, 10.0], "short": [30, -30.0]}


def test_a_lesson_keeps_the_method_to_its_good_hours():
    zones = {"ny_am": [200, 60.0], "ny_lunch": [180, -90.0], "macro": [40, 40.0]}
    got = lessons.fixes(spec(), {"killzone": zones, "side": {"long": [300, 10.0], "short": [200, -60.0]}}, 150)
    assert [s["filters"] for s in got] == [[{"block": "killzone", "name": "ny_am"}], [{"block": "side", "only": "long"}]]
    already = spec(filters=[{"block": "killzone", "name": "ny_pm"}, {"block": "side", "only": "long"}])
    assert lessons.fixes(already, {"killzone": zones, "side": {"long": [300, 1.0], "short": [0, 0.0]}}, 150) == []


def test_parts_that_kept_losing_are_proposed_less():
    memory = lessons.Memory()
    for k in range(30):
        for tf, mean in (("5m", -0.1), ("30m", 0.1)):
            memory.add({"spec": spec(tf=tf), "metrics": {"trades": 100 + k, "expectancy": mean}})
    assert memory.score(spec(tf="30m")) > memory.score(spec(tf="1h")) > memory.score(spec(tf="5m"))


def test_the_search_learns_but_never_stops_exploring(tmp_path):
    loop = Loop(lambda: World(1), tmp_path, workers=1)
    loop.starters = []
    for tf in ("5m", "15m", "1h"):
        for s in (GRAMMAR.sample(loop.rng, f) | {"tf": tf} for f in GRAMMAR.families for _ in range(60)):
            loop.pipe.memory.add({"spec": s, "metrics": {"trades": 100, "expectancy": -0.1}})
    for s in (GRAMMAR.sample(loop.rng, f) | {"tf": "30m"} for f in GRAMMAR.families for _ in range(60)):
        loop.pipe.memory.add({"spec": s, "metrics": {"trades": 100, "expectancy": 0.1}})
    share = np.mean([loop._generate()["tf"] == "30m" for _ in range(400)])
    assert 0.35 < share < 0.75


def test_pms_40_a_losing_context_leads_to_a_corrected_trial(tmp_path):
    loop = Loop(lambda: World(1), tmp_path, workers=1)
    loop.starters, s = [], spec()
    zones = {"ny_am": [200, 60.0], "ny_lunch": [180, -90.0]}
    loop.pipe.take({"id": GRAMMAR.method_id(s), "family": "breakout", "spec": s, "passed": False,
                    "metrics": {"trades": 400, "p": 0.05, "expectancy": 0.02},
                    "review": {"killzone": zones, "side": {"long": [200, 4.0], "short": [200, 4.0]}}}, None)
    want = GRAMMAR.method_id(spec(filters=[{"block": "killzone", "name": "ny_am"}]))
    assert want in {GRAMMAR.method_id(loop._generate()) for _ in range(400)}


def test_trials_carry_their_review_and_the_page_and_claude_see_the_hours(tmp_path):
    from propfinder.web.snapshot import research
    pipe = Pipeline(World(1), Ledger(tmp_path / "l.jsonl"), tmp_path)
    s = GRAMMAR.normal({"tf": "15m", "universe": ["EURUSD"], "setup": {"block": "clock", "hour": 10},
                        "stop": {"kind": "atr"}, "target": {"kind": "rr"}})
    pipe.run(s)
    data = pipe.ledger.of_kind("trial")[0]["data"]
    assert data["review"]["killzone"]["london_close"][0] == data["metrics"]["trades"] > 50
    hours = Pipeline(World(1), Ledger(tmp_path / "l.jsonl"), tmp_path).memory.by_hour()  # remembered after a restart
    assert hours["london_close"]["forex"][0] == data["metrics"]["trades"] and hours["ny_pm"] == {}
    row = next(h for h in research(pipe)["hours"] if h["id"] == "london_close")
    assert row["cells"]["forex"][0] == data["metrics"]["trades"] and "10:00" in row["when"]

    class Searching:
        ledger = pipe.ledger

    Searching.pipe = pipe
    assert "london_close" in prompt(Searching).split("time window")[1]


def test_pms_42_most_new_methods_aim_for_three_times_the_risk_or_more(tmp_path):
    """Asked for by the owner on 2027-01-01. The rest keeps other targets, so that the preference can be checked."""
    loop = Loop(lambda: World(1), tmp_path, workers=1)
    loop.starters = []
    for s in (spec(), spec(tf="15m")):  # promising 2R methods, whose new versions would inherit the 2R
        loop.pipe.take({"id": GRAMMAR.method_id(s), "family": "breakout", "spec": s, "passed": False,
                        "metrics": {"trades": 400, "p": 0.05, "expectancy": 0.02}}, None)
    got = [loop._generate() for _ in range(600)]
    far = np.mean([s["target"].get("rr", 0) >= 3 for s in got])
    assert 0.65 < far < 0.9
    assert all(GRAMMAR.normal(s) == s for s in got)
