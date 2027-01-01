"""Runs jobs in separate processes and outlives any of them."""
import multiprocessing as mp
import os
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool

MAX_DEATHS = 3
JOBS_PER_PROCESS = 200  # then a fresh one takes over, with fresh memory


class WorkerDied(RuntimeError):
    """The process running this job ended without an answer, repeatedly."""


def attempt(f, tries=3):
    """The machine this runs on miscalculates now and then; a real defect fails every time."""
    for left in range(tries - 1, -1, -1):
        try:
            return f()
        except Exception:
            if not left:
                raise


def _start_worker(initializer):
    """Tie the worker's life to its parent, which may be killed without a chance to tell anyone."""
    def leave():
        mp.parent_process().join()
        os._exit(1)
    threading.Thread(target=leave, daemon=True).start()
    if initializer:
        initializer()


def stream(work, next_job, count, initializer=None, idle=None):
    """Yield (job, value, error) as jobs finish. `next_job()` returns None when there is nothing to do; the stream ends
    once nothing is left running either, unless `idle()` says to keep asking. A dead process takes all its siblings'
    jobs down with it, so those are run again, one at a time, which shows which job is the killer. A job that raises
    gets a second chance in a new process, because the memory of the old one may have gone bad."""
    context = mp.get_context("spawn")
    suspects, deaths, raised, pool, running = [], {}, set(), None, {}
    try:
        while True:
            alone = bool(suspects)
            while len(running) < (1 if alone else count):
                job = suspects.pop(0) if suspects else None if alone else next_job()
                if job is None:
                    break
                pool = pool or ProcessPoolExecutor(count, context, _start_worker, (initializer,),
                                                   max_tasks_per_child=JOBS_PER_PROCESS)
                try:
                    running[pool.submit(work, job)] = job
                except BrokenProcessPool:  # it broke since the last look; what else was running is found below
                    suspects.insert(0, job)
                    if not running:
                        pool = None
                    break
            if not running and not suspects:
                if idle is None or not idle():
                    return
                time.sleep(0.5)
                continue
            if not running:
                continue
            done, _ = wait(running, timeout=5, return_when=FIRST_COMPLETED)
            dead = [f for f in done if isinstance(f.exception(), BrokenProcessPool)]
            for f in set(done) - set(dead):
                job = running.pop(f)
                if f.exception() and repr(job) not in raised:
                    raised.add(repr(job))
                    suspects.append(job)
                    continue
                raised.discard(repr(job))
                yield job, None if f.exception() else f.result(), f.exception()
            if suspects and not dead and not running and pool:
                pool.shutdown(wait=False, cancel_futures=True)
                pool = None
            if dead:
                lost = list(running.values())
                running.clear()
                pool.shutdown(wait=False, cancel_futures=True)
                pool = None
                if len(lost) == 1:
                    key = repr(lost[0])
                    deaths[key] = deaths.get(key, 0) + 1
                    if deaths[key] >= MAX_DEATHS:
                        yield lost.pop(), None, WorkerDied("the worker process died three times on this job")
                suspects = lost + suspects
    finally:
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)
