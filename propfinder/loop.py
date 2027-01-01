"""The search that never ends: picks the next method, tests it in a worker, records it, and keeps the chores going."""
import contextlib
import logging
import time
from collections import deque
from functools import partial
from pathlib import Path

import numpy as np

from .files import write_json
from .grammar import TARGETS, SpecError
from .ledger import Ledger
from .lessons import fixes
from .lock import single_instance
from .methods.library import GRAMMAR, STARTERS
from .pipeline import MIN_DISCOVERY, Pipeline, discover_checked
from .workers import stream

log = logging.getLogger(__name__)
WEIGHTS = {"ict": 0.2, "wyckoff": 0.2, "footprint": 0.2, "trend": 0.1, "breakout": 0.1, "reversion": 0.1,
           "session": 0.1}
LEARN = 0.5  # share of choices guided by earlier trials; the rest stays blind, or a wrong lesson would never be undone
OPTIONS = 4  # candidates a guided choice picks the most promising from
FAR, FAR_SHARE = 3.0, 0.7  # the owner's preference (2027-01-01): this share of new methods aims for 3R or more
REFINE = 0.5  # share of generated methods that are new versions of a promising setup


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
        self.pipe = Pipeline(self.market, self.ledger, self.folder, patient=source is None)
        self.level = 1  # every setup gets this many shares of trials; grows when all are used up
        self.starters = [s for s in STARTERS if GRAMMAR.method_id(s) not in self.pipe.known]
        self.rng = np.random.default_rng(self.ledger.trials)

    def _testable(self, spec):
        if not hasattr(self.market, "available"):
            return True
        needs = GRAMMAR.setups[spec["setup"]["block"]].needs == "aggressor"
        return all(self.market.available(s, needs) for s in GRAMMAR.symbols(spec))

    def _generate(self):
        family = str(self.rng.choice(list(WEIGHTS), p=list(WEIGHTS.values())))
        near = sorted((c["near"] for c in self.pipe.clusters.values() if c["near"]
                       and GRAMMAR.family(c["near"][0][2]) == family and not self.pipe.spent(c["near"][0][2], self.level)),
                      key=lambda n: n[0][:2])[:5]
        if near and self.rng.random() < REFINE:
            versions = near[self.rng.integers(len(near))]
            _, _, spec, seen = versions[self.rng.integers(len(versions))]
            better = fixes(spec, seen, MIN_DISCOVERY) if seen and self.rng.random() < LEARN else []
            if better:
                return better[self.rng.integers(len(better))]
            return self._choose(lambda: GRAMMAR.mutate(spec, self.rng))
        return self._choose(lambda: GRAMMAR.sample(self.rng, family))

    def _choose(self, make):
        options = [make() for _ in range(OPTIONS if self.rng.random() < LEARN else 1)]
        if self.rng.random() < FAR_SHARE:
            options = [self._aim_far(s) for s in options]
        return max(options, key=self.pipe.memory.score)

    def _aim_far(self, spec):
        far = [rr for rr in TARGETS["rr"]["rr"] if rr >= FAR]
        if spec["target"].get("rr", 0) >= FAR:
            return spec
        return GRAMMAR.normal(spec | {"target": {"kind": "rr", "rr": far[self.rng.integers(len(far))]}})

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
        full = 0
        for _ in range(2000):
            spec = self._generate()
            id_ = GRAMMAR.method_id(spec)
            if id_ in self.pipe.known or id_ in self.running or not self._testable(spec):
                continue
            if not self.pipe.spent(spec, self.level):
                return self._start(spec)
            full += 1
            if full % 500 == 0:
                self.level += 1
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
                    if self.pipe.patient:
                        self._guard(self.pipe.ripen)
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
