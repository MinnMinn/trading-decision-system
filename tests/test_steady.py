"""The owner's goal: five different setups that earn steadily over the years."""
import numpy as np
import pandas as pd
import pytest
from worlds import World

from propfinder import gate
from propfinder.book import correlation
from propfinder.ledger import Ledger
from propfinder.loop import Loop
from propfinder.methods.library import GRAMMAR
from propfinder.pipeline import DEPTH, MAX_LOOKS, Pipeline, cluster
from propfinder.stats import years

LAYERS = {"discovery": 0.1, "confirmation": 0.08, "sealed": 0.06}
GOOD = [[y, 40, 3.0] for y in range(2018, 2026)]
SEALED = {"trades": 80, "span_days": 400.0, "p": 0.001}


def spec(hour=10, symbol="EURUSD", **more):
    return GRAMMAR.normal({"tf": "15m", "universe": [symbol], "setup": {"block": "clock", "hour": hour},
                           "stop": {"kind": "atr"}, "target": {"kind": "rr"}} | more)


def test_pms_34_a_setup_is_steady_only_when_everything_holds():
    assert gate.steady(LAYERS, GOOD, SEALED, 0.03) == ()
    assert "niêm phong" in gate.steady(LAYERS | {"sealed": -0.01}, GOOD, SEALED, 0.03)[0]
    assert "may rủi" in gate.steady(LAYERS, GOOD, SEALED | {"p": 0.04}, 0.03)[0]
    bad = [[y, 40, -1.0 if y < 2021 else 3.0] for y in range(2018, 2026)]  # 5 of 8 years
    assert "năm" in gate.steady(LAYERS, bad, SEALED, 0.03)[0]
    assert "năm" in gate.steady(LAYERS, GOOD[:4], SEALED, 0.03)[0]
    assert gate.steady(LAYERS, [*GOOD, [2026, 3, -2.0]], SEALED, 0.03) == ()
    thin = [[y, 9, -50.0] for y in range(2015, 2018)]  # few trades are no excuse for a losing year
    assert "năm" in gate.steady(LAYERS, [*thin, *GOOD[:5]], SEALED, 0.03)[0]
    assert "năm" in gate.steady(LAYERS, [[y, 3, 9.0] for y in range(2015, 2022)], SEALED, 0.03)[0]


def test_years_add_up():
    t = pd.DataFrame({"entry_ts": [1_577_836_800 - 1, 1_577_836_800, 1_600_000_000], "r": [1.0, -1.0, 3.0]})
    assert years(t) == [[2019, 1, 1.0], [2020, 2, 2.0]]


def test_pms_35_luck_allowed_for_steady_setups_only_shrinks_and_is_apart_from_the_fund_label(tmp_path):
    book = Ledger(tmp_path / "l.jsonl")
    for i in "abc":
        book.open_sealed(i, [i], fund=False, steady=True)
    got = [r["data"]["steady_alpha"] for r in book.of_kind("sealed_open")]
    assert got == [pytest.approx(gate.sealed_alpha(k)) for k in (1, 2, 3)]
    assert book.open_sealed("d", ["d"]) == pytest.approx(gate.sealed_alpha(1))
    book.add("sealed_result", {"id": "c", "label": "TRƯỢT", "steady": {"passed": True}})
    book.open_sealed("e", ["e"], fund=False, steady=True)
    assert book.opening("e")["steady_alpha"] == pytest.approx(gate.sealed_alpha(4))  # a success earns nothing back


def record(pipe, s, p, mean, passed=True):
    id_ = GRAMMAR.method_id(s)
    t = pd.DataFrame({"r": [1.0, -0.9] * 100, "entry_ts": 1_500_000_000 + 86400 * 2 * np.arange(200)})
    t["exit_ts"] = t.entry_ts + 60
    pipe.take({"id": id_, "family": "session", "spec": s, "passed": passed,
               "metrics": {"trades": 200, "p": p, "expectancy": mean}}, t)
    return id_


def variants(n):
    rng, seen = np.random.default_rng(0), {}
    while len(seen) < n:
        s = GRAMMAR.mutate(spec(), rng)
        if cluster(s) == cluster(spec()):
            seen[GRAMMAR.method_id(s)] = s
    return list(seen.values())


@pytest.fixture
def patient(tmp_path):
    pipe = Pipeline(World(1), Ledger(tmp_path / "l.jsonl"), tmp_path, patient=True)
    pipe.asked = []
    pipe.confirm = lambda id_: (pipe.asked.append(id_), pipe.looked(id_))
    return pipe


def test_only_the_best_version_of_an_explored_setup_is_confirmed(patient):
    some = variants(DEPTH)
    ids = [record(patient, s, 0.001 if k == 3 else 0.01, 0.1) for k, s in enumerate(some[:-1])]
    patient.ripen()
    assert not patient.asked  # not explored far enough yet
    record(patient, some[-1], 0.5, 0.01, passed=False)
    patient.ripen()
    patient.ripen()
    assert patient.asked == [ids[3]]


def test_a_lucky_peak_among_losing_versions_is_not_confirmed(patient):
    some = variants(DEPTH)
    record(patient, some[0], 0.001, 0.2)
    for s in some[1:]:
        record(patient, s, 0.9, -0.1, passed=False)
    patient.ripen()
    assert not patient.asked


def test_pms_37_a_setup_gets_few_looks_at_confirmation_data(patient):
    for s in variants(DEPTH * 4 * MAX_LOOKS):
        record(patient, s, 0.01, 0.1)
        patient.ripen()
    assert len(patient.asked) == MAX_LOOKS
    assert patient.spent(spec(), 1)


def test_known_setups_are_not_searched_again_until_everything_was_covered(tmp_path):
    loop = Loop(lambda: World(1), tmp_path, workers=1)
    loop.starters = []
    for _ in range(300):
        s = loop.next_job()
        loop.running.clear()
        loop.pipe.failed(s, ValueError("x"))
    most = max(c["tried"] for c in loop.pipe.clusters.values())
    assert most <= 6  # wide first: no setup without promise gets more than its share


def test_pms_38_the_goal_is_reached_by_a_real_edge_and_never_ends_the_search(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "MIN_YEARS", 2)
    pipe = Pipeline(World(1, edge=2e-4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    pipe.run(spec())
    got = pipe.ledger.of_kind("sealed_result")[0]["data"]
    assert got["steady"]["passed"] and got["steady"]["years"]
    assert pipe.proven() == [GRAMMAR.method_id(spec())]
    pipe.run(spec(exit={"hold": "3h"}))  # nearly the same trades: must not count as a second setup
    assert len(pipe.proven()) == 1


def test_luck_alone_proves_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "MIN_YEARS", 2)
    pipe = Pipeline(World(4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    for h in (2, 3, 4, 8, 9, 10, 11):
        pipe.run(spec(h))
    assert pipe.proven() == []


def test_a_setup_that_cannot_be_confirmed_does_not_block_the_others(patient):
    first = [record(patient, s, 0.001 if k == 0 else 0.01, 0.1) for k, s in enumerate(variants(DEPTH))]
    other = [record(patient, GRAMMAR.normal(s | {"universe": ["GBPUSD"]}), 0.001 if k == 0 else 0.01, 0.1)
             for k, s in enumerate(variants(DEPTH))]
    asked = []

    def confirm(id_):
        asked.append(id_)
        if id_ == first[0]:
            raise OSError("disk says no")
        patient.looked(id_)

    patient.confirm = confirm
    with pytest.raises(OSError):
        patient.ripen()
    assert asked == [first[0], other[0]]
    patient.ripen()
    assert asked == [first[0], other[0]]  # tried again after a restart, not after every single trial


def days(first, n, signs):
    return pd.DataFrame({"r": [signs[k % len(signs)] for k in range(n)],
                         "entry_ts": 1_500_000_000 + 86400 * np.arange(first, first + n)})


def test_copies_are_recognised_when_their_histories_only_overlap_partly():
    pattern = [1.0, -1.0, 2.0, -0.5, -1.0]
    assert correlation(days(0, 400, pattern), days(300, 400, pattern)) == pytest.approx(1.0)
    assert correlation(days(0, 100, pattern), days(300, 100, pattern)) == 0.0
    assert correlation(days(0, 302, pattern), days(300, 400, pattern)) == 0.0  # two days say nothing


def test_pms_36_the_same_setup_is_never_counted_twice(patient):
    one, two = (record(patient, s, 0.01, 0.1) for s in variants(2))
    for i in (one, two):
        patient._save(i, "confirmation", days(0, 2500, [1.0, -0.2]))
    assert patient._looks_steady(two)
    patient.proven = lambda: [one]
    monotone = days(0, 2500, [1.0, 1.0, -0.2, 0.3])
    monotone["entry_ts"] += 86400 * 5000  # no day in common, so no correlation
    patient._save(two, "confirmation", monotone)
    assert not patient._looks_steady(two)


def test_a_confirmed_setup_is_judged_even_if_the_program_died_right_after(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "MIN_YEARS", 2)
    pipe = Pipeline(World(1, edge=2e-4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    with monkeypatch.context() as m:
        m.setattr(pipe, "_maybe_open", lambda *a: None)
        pipe.run(spec())
    again = Pipeline(World(1, edge=2e-4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    assert not again.proven()
    again.retry_waiting()
    assert again.proven() == [GRAMMAR.method_id(spec())]


def test_a_crashed_opening_and_an_old_waiting_record_are_finished(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "MIN_YEARS", 2)
    pipe = Pipeline(World(1, edge=2e-4), Ledger(tmp_path / "l.jsonl"), tmp_path)
    with monkeypatch.context() as m:
        m.setattr(pipe, "judge", lambda *a: None)
        m.setattr(pipe, "_maybe_open", lambda i, members, plan: pipe.try_sealed(i, members, plan, False, True))
        pipe.run(spec())
    pipe.retry_waiting()
    got = pipe.ledger.of_kind("sealed_result")[0]["data"]
    assert got["steady"]["passed"] and got["label"] == "TRƯỢT"  # steady alone is never ĐẠT
    other = spec(9)
    with monkeypatch.context() as m:
        m.setattr(pipe, "_maybe_open", lambda *a: None)
        pipe.run(other)
    id_ = GRAMMAR.method_id(other)
    assert id_ in pipe.confirmed
    pipe.ledger.add("waiting", {"id": id_, "members": [id_], "since": 0})  # as written before this goal existed
    pipe.retry_waiting()
    assert pipe.ledger.opening(id_)["alpha"] is not None and "steady_alpha" not in pipe.ledger.opening(id_)


def test_after_a_restart_the_best_confirmed_setups_are_judged_first(patient):
    ids = [record(patient, GRAMMAR.normal(spec() | {"universe": [s]}), 0.01, 0.1)
           for s in ("EURUSD", "GBPUSD", "AUDUSD", "USDCAD", "USDJPY", "USDCHF")]
    for k, i in enumerate(ids):
        patient.ledger.add("confirm", {"id": i, "passed": True, "metrics": {"p": 0.006 - k / 1000}, "plan": {}})
        patient.confirmed.add(i)
    asked = []
    patient._maybe_open = lambda i, *rest: asked.append(i)
    patient.retry_waiting()
    assert asked == ids[::-1]


def test_pms_44_an_old_pass_is_judged_again_by_the_rule_of_today(patient, tmp_path):
    id_ = record(patient, spec(), 0.001, 0.1)  # the ledger says p = 0.001
    day = 1_500_000_000 + 86400 * np.arange(200)
    lucky = pd.DataFrame({"entry_ts": day, "exit_ts": day + 60, "r": np.where(np.arange(200) % 2, 1.0, -0.98)})
    patient._save(id_, "discovery", lucky)
    again = Pipeline(patient.market, patient.ledger, tmp_path, patient=True)
    assert id_ not in again.clusters[cluster(spec())]["passes"]
    patient._save(id_, "discovery", lucky.assign(r=np.where(np.arange(200) % 2, 1.0, -0.5)))
    again = Pipeline(patient.market, patient.ledger, tmp_path, patient=True)
    assert id_ in again.clusters[cluster(spec())]["passes"]


@pytest.mark.parametrize("damage", [lambda f: f.write_text('{"entry_ts":{"0":15'), lambda f: f.unlink()])
def test_a_pass_whose_trades_are_lost_is_dropped_and_the_program_still_starts(patient, tmp_path, damage):
    id_ = record(patient, spec(), 0.001, 0.1)
    damage(patient.folder / f"{id_}.discovery.json")
    again = Pipeline(patient.market, patient.ledger, tmp_path, patient=True)
    assert id_ not in again.clusters[cluster(spec())]["passes"]


def test_trades_are_on_disk_before_the_ledger_says_they_passed(patient, monkeypatch):
    def full_disk(*_):
        raise OSError("disk full")
    monkeypatch.setattr(patient, "_save", full_disk)
    with pytest.raises(OSError):
        record(patient, spec(), 0.001, 0.1)
    assert patient.ledger.trials == 0
