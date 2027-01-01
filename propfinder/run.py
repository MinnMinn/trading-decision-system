"""The background system: a supervisor and the programs it keeps alive."""
import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from .files import write_json
from .lock import AlreadyRunning, single_instance

STATE = Path("data/state")
DATA = Path("data/market")
DAY = 86400
WORKERS = 2  # leaves memory and processors for the owner's other programs
PULL_HOUR = 6  # UTC; by then the exchange has published the day before
SESSION = 6 * 3600  # then the supervisor starts a new process, because this machine's memory is not reliable
WARM_UP = 400 * DAY  # history a live method may look back on
LOG_SIZE = 5_000_000
PARENT = "PROPFINDER_PARENT"  # tells a program which process it belongs to
log = logging.getLogger(__name__)


def _read(path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return default


class NewDay:
    """Moves the research clock once a day's prices are downloaded, and on every start finishes what was interrupted."""

    def __init__(self, loop, state):
        self.loop, self.state, self.seen = loop, state, None

    def __call__(self):
        pulled = _read(self.state / "pulled.json", {}).get("day", 0)
        if not pulled or pulled == self.seen:
            return
        self.loop.market.now = pulled  # sealed data grows only once its day is downloaded
        self.loop.market.forget()
        self.loop.pipe.retry_waiting()
        self.seen = pulled


# ---- the programs ----
def search(state):
    """The endless search and everything derived from its ledger."""
    from .follow import follow_list
    from .ideas import Ideas
    from .loop import Loop, lower_priority
    from .market import StoreMarket
    from .web.snapshot import research

    lower_priority()
    loop = Loop(StoreMarket, state, workers=WORKERS)
    ideas, shown = Ideas(loop, state), []

    def snapshot():
        version = len(loop.ledger.records)
        if [version] != shown:
            write_json(state / "snapshot.json", research(loop.pipe))
            shown[:] = [version]

    for name, every, chore in (("Ngày mới", 300, NewDay(loop, state)), ("Ghép bộ", 600, loop.pipe.assemble_books),
                               ("Danh sách theo dõi", 60, lambda: write_json(state / "follow.json", follow_list(loop.pipe))),
                               ("Ý tưởng", 5, lambda: ideas.tick(time.time())), ("Trang", 2, snapshot)):
        loop.chores[name] = [every, chore, 0.0]
    loop.run(SESSION)


def executor(state):
    """(demo order handling, MT5 module), attached to the terminal the owner is logged in to."""
    from .data import mt5
    from .live.brakes import Brakes
    from .live.broker import Broker
    from .live.executor import Executor
    from .live.news import Calendar

    terminal = mt5.connect()
    return Executor(Broker(terminal), Brakes(state / "brakes.json"), Calendar(state / "news.json"), state), terminal


def describe(trader, now):
    """What the page tells about the account: shares only, never an amount."""
    account, s = trader.broker.account(), trader.brakes.state
    blocked = ("đang có file STOP" if trader.stop_file.exists() else
               trader.broker.ready() or trader.brakes.refuse(0.0, 0.0) or trader.calendar.refuse("EURUSD", now))
    losses = {}
    if s and account is not None:
        losses = {"day_loss": round((s["day_start"] - account.equity) / s["start"], 5),
                  "total_loss": round((s["start"] - account.equity) / s["start"], 5)}
    return {"brakes": {"blocked": blocked, **losses}, "news": trader.calendar.upcoming(now, 72)}


def live(state):
    """Paper trades and demo orders on new prices."""
    from .live.feed import LiveMarket, source
    from .live.runner import Runner

    trader, terminal = executor(state)
    market = LiveMarket(DATA, source(terminal), int(time.time()) // DAY * DAY - WARM_UP)
    runner, calendar_at, pulled = Runner(state, market, trader, lambda now: describe(trader, now)), 0, None
    while True:
        now = time.time()
        if (day := _read(state / "pulled.json", {}).get("day")) != pulled:
            pulled = day
            market.forget()  # the files now hold the finished day, with the trades inside its bars
        if now >= calendar_at:
            calendar_at = now + (3600 if trader.calendar.refresh(now) else 300)
        runner.step(now)
        time.sleep(2)


def web(state):
    from .web.server import make_server
    make_server(state).serve_forever()


def pull(state):
    from .data.pull import alone, pull_daily
    with alone():
        pull_daily()


PARTS = {"search": search, "live": live, "web": web, "pull": pull}


# ---- keeping them alive ----
def leave_with_parent():
    """End when the supervisor does, however it died. Not by reading a pipe: on Windows a thread that waits on
    standard input blocks every library that looks at it while loading."""
    if PARENT not in os.environ or sys.platform != "win32":
        return
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    parent = kernel.OpenProcess(0x100000, False, int(os.environ[PARENT]))  # the right to wait for its end

    def wait():
        if parent:
            kernel.WaitForSingleObject(ctypes.c_void_p(parent), 0xFFFFFFFF)
        os._exit(1)
    threading.Thread(target=wait, daemon=True).start()


def command(name):
    return [sys.executable, "-m", "propfinder", name]


class Child:
    """A program that is started again whenever it ends, sooner the longer it had lasted."""

    def __init__(self, name, argv, logs):
        self.name, self.argv, self.log = name, argv, Path(logs) / f"{name}.log"
        self.process, self.started, self.wait, self.next = None, 0.0, 2.0, 0.0

    def start(self, now):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        if self.log.exists() and self.log.stat().st_size > LOG_SIZE:
            self.log.replace(self.log.with_suffix(".old.log"))
        with open(self.log, "ab") as out:
            self.process = subprocess.Popen(self.argv, stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                            env={**os.environ, PARENT: str(os.getpid())},
                                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.started = now

    def look(self, now):
        """Start, or start again after a pause that doubles up to a minute."""
        if self.process is None:
            if now >= self.next:
                self.start(now)
        elif self.process.poll() is not None:
            self.wait = 2.0 if now - self.started > 600 else min(60.0, self.wait * 2)
            self.next, self.process = now + self.wait, None

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait(10)


class DailyPull(Child):
    """Once a day after PULL_HOUR, until it has succeeded for that day."""

    def __init__(self, state):
        super().__init__("pull", command("pull"), state / "logs")
        self.marker, self.day = state / "pulled.json", 0

    def look(self, now):
        if self.process is None:
            day = int(now - PULL_HOUR * 3600) // DAY * DAY
            if day > _read(self.marker, {}).get("day", 0) and now >= self.next:
                self.day = day
                self.start(now)
        elif self.process.poll() is not None:
            if self.process.returncode == 0:
                write_json(self.marker, {"day": self.day})
            self.next, self.process = now + 900, None


@contextlib.contextmanager
def _turn(path, patience=60):
    """The lock, after giving a supervisor that is just being stopped time to leave."""
    end = time.time() + patience
    while True:
        try:
            with single_instance(path):
                yield
                return
        except AlreadyRunning:
            if time.time() >= end:
                raise
            time.sleep(0.5)


def supervise(state, children=None, pause=1.0):
    state.mkdir(parents=True, exist_ok=True)
    with _turn(state / "run.lock"):
        children = children or [*(Child(n, command(n), state / "logs") for n in ("search", "live", "web")), DailyPull(state)]
        try:
            while True:
                for c in children:
                    c.look(time.time())
                time.sleep(pause)
        finally:
            for c in children:
                c.stop()


def report(state, now):
    """The state of things in a few lines."""
    from .web.document import combined
    d = combined(state, now)
    s, r = d["status"], d["research"]
    lines = [f"Tìm kiếm: {'mất tín hiệu' if d['lost'] else 'đang chạy'}, {s.get('trials', 0)} phép thử",
             "Giá mới: " + ("chưa chạy" if not d["live"] else "mất tín hiệu" if d["live_lost"] else "đang chạy")]
    if d["live"] and d["live"].get("brakes"):
        lines.append("Lệnh demo: " + (d["live"]["brakes"]["blocked"] or "sẵn sàng"))
    if r:
        if "goal" in r:  # a snapshot written before an update has none
            lines.append(f"Setup ổn định: {r['goal']['found']}/{r['goal']['need']}")
        lines += [f"  {f['name']:<20} thử {f['tried']:>6}  vòng 1 {f['discovery']:>4}  vòng 2 {f['confirm']:>4}  "
                  f"ĐẠT {f['passed']:>3}" for f in r["families"]]
    lines += [f"Sự cố: {e['text']}" for e in (s.get("errors") or [])[-3:]]
    return "\n".join(lines)
