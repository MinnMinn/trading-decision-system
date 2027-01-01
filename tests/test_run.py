import json
import re
import subprocess
import sys
import time
from types import SimpleNamespace

from propfinder import run
from propfinder.live.brakes import PHRASE, Brakes
from propfinder.live.democheck import KEY, check
from propfinder.run import Child, DailyPull, describe
from propfinder.web.document import combined
from propfinder.web.publish import write_page

SLEEP = "import sys,time\nfrom propfinder.run import leave_with_parent\nleave_with_parent()\nimport numpy, pandas, numba\nprint('up',flush=True)\ntime.sleep(60)"


def wait_for(look, seconds=20):
    end = time.time() + seconds
    while time.time() < end:
        if look():
            return True
        time.sleep(0.05)
    return False


def test_a_program_that_ends_is_started_again(tmp_path):
    c = Child("x", [sys.executable, "-c", "print('hi')"], tmp_path)
    c.look(100.0)
    assert wait_for(lambda: c.process.poll() is not None)
    c.look(101.0)
    c.look(104.0)
    assert c.process is None  # it waits a little longer after every quick end
    c.look(105.0)
    assert c.process is not None
    c.stop()
    assert wait_for(lambda: (tmp_path / "x.log").read_text().count("hi") >= 1)


def test_programs_end_with_their_supervisor(tmp_path):
    parent = subprocess.Popen([sys.executable, "-c", f"""
import sys,time
from propfinder.run import Child
c=Child("x",[sys.executable,"-c",{SLEEP!r}],{str(tmp_path)!r})
c.start(time.time())
while "up" not in c.log.read_text(): time.sleep(.05)
print(c.process.pid,flush=True)
time.sleep(60)"""], stdout=subprocess.PIPE, text=True)
    assert parent.stdout.readline().strip()
    log = tmp_path / "x.log"
    parent.kill()
    parent.wait()
    assert wait_for(lambda: _free(log)), "the child outlived its supervisor"


def _free(path):
    """Windows lets a log be renamed only when nobody holds it open."""
    if sys.platform != "win32":
        return True
    try:
        path.rename(path.with_suffix(".free"))
    except PermissionError:
        return False
    return True


def test_daily_data_is_pulled_once_and_again_after_a_failure(tmp_path):
    day = 20_000 * 86400
    p = DailyPull(tmp_path)
    p.argv = [sys.executable, "-c", "import sys; sys.exit(1)"]
    p.look(day + 7 * 3600)
    assert wait_for(lambda: p.process.poll() is not None)
    p.look(day + 7 * 3600 + 5)
    assert not p.marker.exists()
    p.argv = [sys.executable, "-c", "pass"]
    p.look(day + 7 * 3600 + 10)
    assert p.process is None
    p.look(day + 8 * 3600)
    assert wait_for(lambda: p.process.poll() is not None)
    p.look(day + 8 * 3600 + 5)
    assert json.loads(p.marker.read_text())["day"] == day
    p.look(day + 20 * 3600)
    p.look(day + 86400 + 5 * 3600)  # the exchange has not published yesterday yet
    assert p.process is None
    p.look(day + 86400 + 7 * 3600)
    assert p.process is not None
    p.stop()


def test_pms_21_release_reaches_the_running_program(tmp_path):
    now = 1_790_000_000
    running = Brakes(tmp_path / "brakes.json")
    running.update(now, 100_000)
    running.update(now, 91_000)
    assert "8%" in running.refuse(0.01, 0)
    Brakes(tmp_path / "brakes.json").release(PHRASE, 91_000)
    running.update(now, 91_000)
    assert running.refuse(0.01, 0) is None
    running.update(now, 83_000)
    assert "8%" in running.refuse(0.01, 0)


def test_pms_30_claude_page_holds_the_same_data_and_cannot_break_out(tmp_path):
    (tmp_path / "status.json").write_text(json.dumps({"at": 5, "errors": [{"at": 1, "text": "</script><b>"}]}), "utf-8")
    page = write_page(tmp_path, 10).read_text("utf-8")
    inside = re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S)[1]
    assert json.loads(inside) == combined(tmp_path, 10) | {"public": True}


def test_sec_9_account_facts_are_shares_only(tmp_path):
    brakes = Brakes(tmp_path / "b.json")
    brakes.update(1_790_000_000, 100_000.0)
    account = SimpleNamespace(equity=98_750.0, login=42)
    trader = SimpleNamespace(brakes=brakes, stop_file=tmp_path / "STOP", broker=SimpleNamespace(
        account=lambda: account, ready=lambda: None), calendar=SimpleNamespace(
        refuse=lambda s, n: None, upcoming=lambda n, h: []))
    got = describe(trader, 1_790_000_000)
    assert got == {"brakes": {"blocked": None, "day_loss": 0.0125, "total_loss": 0.0125}, "news": []}


def test_report_names_every_family(tmp_path):
    (tmp_path / "snapshot.json").write_text(json.dumps({"families": [
        {"name": "ICT", "tried": 3, "discovery": 1, "confirm": 0, "passed": 0}]}), "utf-8")
    assert "ICT" in run.report(tmp_path, 1e9) and "mất tín hiệu" in run.report(tmp_path, 1e9)


def test_pms_25_demo_check_places_with_a_stop_and_closes(tmp_path):
    from propfinder.live.broker import Held, Refused
    sent, held = [], Held(7, KEY, "BTCUSD", 1, 0.01, 100.0, 99.7)

    class Fake:
        t = SimpleNamespace(history_deals_get=lambda position: [SimpleNamespace(commission=-0.1, fee=0.0)])
        ready = staticmethod(lambda: None)
        quote = staticmethod(lambda s: (99.99, 100.0))
        spec = staticmethod(lambda s: {"volume_min": 0.01, "trade_tick_size": 1, "trade_tick_value": 1})
        positions = staticmethod(lambda: [held] if sent and sent[-1] != "closed" else [])
        outcome = staticmethod(lambda ticket: (100.0, -0.1) if sent[-1] == "closed" else None)

        def place(self, order, target, key, *_):
            if order.symbol == "EURUSD":
                raise Refused("thị trường đóng cửa")
            sent.append(order)

        def close(self, h):
            sent.append("closed")

    trader, said = SimpleNamespace(broker=Fake(), stop_file=tmp_path / "STOP"), []
    assert check(trader, said.append) == 0
    assert sent[0].stop < sent[0].entry and sent[-1] == "closed"
    trader.stop_file.touch()
    assert check(trader, said.append) == 1 and "STOP" in said[-1]


def test_a_new_supervisor_waits_for_the_old_one_to_leave(tmp_path):
    """Seen here: a reinstall started the new one a moment too early, it gave up, and nothing ran."""
    import threading

    from propfinder.lock import single_instance
    began, release = threading.Event(), threading.Event()

    class Stop(Exception):
        pass

    class Probe:
        def look(self, now):
            assert release.is_set()
            began.set()
            raise Stop

        def stop(self):
            pass

    def second():
        try:
            run.supervise(tmp_path, [Probe()])
        except Stop:
            pass

    with single_instance(tmp_path / "run.lock"):
        t = threading.Thread(target=second)
        t.start()
        time.sleep(1)
        assert t.is_alive()
        release.set()
    assert began.wait(5)
    t.join()


def test_waiting_methods_are_looked_at_after_every_start(tmp_path):
    from types import SimpleNamespace
    calls = []
    loop = SimpleNamespace(market=SimpleNamespace(now=86400, forget=lambda: calls.append("forget")),
                           pipe=SimpleNamespace(retry_waiting=lambda: calls.append("retry")))
    look = run.NewDay(loop, tmp_path)
    look()
    assert not calls  # nothing downloaded yet
    (tmp_path / "pulled.json").write_text('{"day": 86400}')
    look()
    look()
    assert calls == ["forget", "retry"]
    (tmp_path / "pulled.json").write_text('{"day": 172800}')
    look()
    assert calls.count("retry") == 2 and loop.market.now == 172800
