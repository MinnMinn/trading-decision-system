import os
import time
from pathlib import Path

from propfinder.workers import stream


def work(job):
    kind, where = job
    flag = Path(where)
    if kind == "dies once" and not flag.exists():
        flag.touch()
        os._exit(3)
    if kind == "always dies":
        os._exit(3)
    if kind == "raises":
        raise ValueError("bad job")
    time.sleep(0.01)
    return kind.upper()


def test_pms_15_isolation_a_dead_worker_loses_no_job(tmp_path):
    jobs = [("fine", "")] * 6 + [("dies once", str(tmp_path / "x")), ("raises", ""), ("always dies", "")] + [("fine", "")] * 6
    supply = iter(jobs)
    got = {}
    for job, value, error in stream(work, lambda: next(supply, None), 3):
        got.setdefault(job[0], []).append(value if error is None else type(error).__name__)
    assert got == {"fine": ["FINE"] * 12, "dies once": ["DIES ONCE"], "raises": ["ValueError"],
                   "always dies": ["WorkerDied"]}
