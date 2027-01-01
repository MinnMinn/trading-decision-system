"""The search that never ends: picks the next method, tests it in a worker, records it, and keeps the chores going."""
import contextlib
import json
import logging
import os
import time
from collections import deque
from functools import partial
from pathlib import Path

import numpy as np

from .grammar import SpecError
from .ledger import Ledger
from .lock import single_instance
from .methods.library import GRAMMAR, STARTERS
from .pipeline import Pipeline, discover_checked
from .workers import stream

log = logging.getLogger(__name__)
WEIGHTS = {"ict": 0.2, "wyckoff": 0.2, "footprint": 0.2, "trend": 0.1, "breakout": 0.1, "reversion": 0.1,
           "session": 0.1}
REFINE = 0.5  # share of generated methods that are neighbours of a promising one
PROMISING_P = 0.1


def write_json(path, value):
    """Replace a JSON file in one step. Windows refuses while somebody reads it, so try again shortly."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    for left in range(50, -1, -1):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if not left:
                tmp.unlink()
                raise
            time.sleep(0.05)


_market = None


def _work(factory, spec):
    """Runs in a worker, which keeps its market between jobs."""
    global _market
    if _market is None:
        _market = factory()
    return discover_checked(spec, _market)


class Loop:
    """`factory` makes the market, here and in every worker. `chores` is name -> (seconds between runs, function)."""

    def __init__(self, factory, folder, workers=3, source=None, chores=None):
        self.factory, self.folder, self.workers, self.source = factory, Path(folder), workers, source
        self.chores = {k: [every, f, 0.0] for k, (every, f) in (chores or {}).items()}
        self.errors, self.running, self.stop_at, self.started = deque(maxlen=30), {}, None, time.time()
        self.ideas = deque()  # methods proposed from outside, already checked
        self.folder.mkdir(parents=True, exist_ok=True)
        self.ledger = Ledger(self.folder / "ledger.jsonl")
        self.market = factory()
        self.pipe = Pipeline(self.market, self.ledger, self.folder)
        self.starters = [s for s in STARTERS if GRAMMAR.method_id(s) not in self.pipe.known]
        self.promising = {}
        for r in self.ledger.of_kind("trial"):
            self._note(r["data"])
        self.rng = np.random.default_rng(self.ledger.trials)

    def _note(self, data):
        m = data.get("metrics") or {}
        if m.get("trades", 0) >= 100 and m.get("p", 1) <= PROMISING_P:
            self.promising[data["id"]] = (m["p"], data["spec"])

    def _testable(self, spec):
        if not hasattr(self.market, "available"):
            return True
        needs = GRAMMAR.setups[spec["setup"]["block"]].needs == "aggressor"
        return all(self.market.available(s, needs) for s in spec["universe"])

    def _generate(self):
        family = str(self.rng.choice(list(WEIGHTS), p=list(WEIGHTS.values())))
        near = sorted((p, i) for i, (p, s) in self.promising.items() if GRAMMAR.family(s) == family)[:20]
        if near and self.rng.random() < REFINE:
            return GRAMMAR.mutate(self.promising[near[self.rng.integers(len(near))][1]][1], self.rng)
        return GRAMMAR.sample(self.rng, family)

    def next_job(self):
        """Ideas first, then the starting library, then generated methods. Never one that is known or running."""
        if self.stop_at and time.time() >= self.stop_at:
            return None
        if self.source is not None:
            return self._start(next(self.source, None))
        if self.ideas:
            return self._start(self.ideas.popleft())
        for i, spec in enumerate(self.starters):
            if self._testable(spec):
                return self._start(self.starters.pop(i))
        for _ in range(2000):
            spec = self._generate()
            id_ = GRAMMAR.method_id(spec)
            if id_ not in self.pipe.known and id_ not in self.running and self._testable(spec):
                return self._start(spec)
        return None

    def _start(self, spec):
        if spec is not None:
            self.running[GRAMMAR.method_id(spec)] = spec
        return spec

    def propose(self, spec):
        """Queue an outside idea. Raises SpecError when it is malformed or not new."""
        spec = GRAMMAR.normal(spec)
        id_ = GRAMMAR.method_id(spec)
        if id_ in self.pipe.known or id_ in self.running or any(GRAMMAR.method_id(s) == id_ for s in self.ideas):
            raise SpecError("đã thử phương pháp này rồi")
        if not self._testable(spec):
            raise SpecError("chưa có dữ liệu cho mã này")
        self.ideas.append(spec)
        return id_

    def problem(self, text):
        log.error(text)
        self.errors.append({"at": int(time.time()), "text": text[:300]})

    def _chores(self):
        for name, job in self.chores.items():
            every, run, last = job
            if time.time() - last >= every:
                job[2] = time.time()
                try:
                    run()
                except Exception as e:  # a chore may fail; the search and the other chores go on
                    self.problem(f"{name}: {type(e).__name__}: {e}")

    def status(self):
        write_json(self.folder / "status.json", {
            "at": time.time(), "started": self.started, "trials": self.ledger.trials, "workers": self.workers,
            "running": [{"id": i, "family": GRAMMAR.family(s), "block": s["setup"]["block"], "tf": s["tf"],
                         "universe": s["universe"]} for i, s in self.running.items()],
            "waiting_ideas": len(self.ideas), "starters_left": len(self.starters), "errors": list(self.errors)})

    def run(self, seconds=None):
        """Work until the time is up, or for ever."""
        with single_instance(self.folder / "loop.lock"):
            self.stop_at = time.time() + seconds if seconds else None
            for id_ in self.pipe.unfinished():
                self._guard(partial(self.pipe.confirm, id_))
            self.status()
            live = self.source is None
            for spec, got, error in stream(partial(_work, self.factory), self._tick, self.workers,
                                           idle=lambda: live and not (self.stop_at and time.time() >= self.stop_at)):
                self.running.pop(GRAMMAR.method_id(spec), None)
                if error:
                    self.pipe.failed(spec, error)
                    self.problem(f"{GRAMMAR.method_id(spec)}: {type(error).__name__}: {error}")
                else:
                    self._guard(partial(self.pipe.take, *got))
                    self._note(got[0])
                self.status()
            self._chores()
            self.status()

    def _tick(self):
        """Called whenever a worker could take a job."""
        self._chores()
        return self.next_job()

    def _guard(self, step):
        try:
            step()
        except Exception as e:
            self.problem(f"{type(e).__name__}: {e}")


def lower_priority():
    """Let the owner's other programs go first."""
    with contextlib.suppress(Exception):
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass(ctypes.c_void_p(kernel.GetCurrentProcess()), 0x4000)  # below normal
