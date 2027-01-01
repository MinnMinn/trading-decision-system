import multiprocessing
import os
import subprocess
import sys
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
    if kind == "raises in one process":  # its memory went bad: this process fails at everything from now on
        if not flag.exists():
            flag.write_text(str(os.getpid()))
        if flag.read_text() == str(os.getpid()):
            raise ValueError("impossible")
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


def test_a_process_gone_bad_does_not_spoil_its_later_jobs(tmp_path):
    """Seen here: after one bad bit in memory, twenty jobs in a row failed on a line that cannot fail."""
    job = ("raises in one process", str(tmp_path / "pid"))
    supply = iter([job] * 4)
    assert [error for _, _, error in stream(work, lambda: next(supply, None), 1)] == [None] * 4


def _report_and_wait(folder):
    import os
    import time
    (Path(folder) / f"{os.getpid()}.pid").write_text("")
    time.sleep(60)


def test_pms_14_resume_workers_end_with_their_parent(tmp_path):
    """A killed search must not leave workers behind that fill the memory."""
    code = f"""if __name__ == "__main__":
    import sys
    sys.path.insert(0, {str(Path(__file__).parent)!r})
    from test_workers import _report_and_wait
    from propfinder.workers import stream
    jobs = iter([{str(tmp_path)!r}] * 2)
    list(stream(_report_and_wait, lambda: next(jobs, None), 2))
"""
    script = tmp_path / "go.py"
    script.write_text(code)
    proc = subprocess.Popen([sys.executable, str(script)])
    wait_for(lambda: len(list(tmp_path.glob("*.pid"))) == 2)
    pids = [int(p.stem) for p in tmp_path.glob("*.pid")]
    subprocess.run(["taskkill", "/F", "/PID", str(real_parent(pids[0]))], check=True, capture_output=True)
    proc.wait(10)
    wait_for(lambda: not any(alive(p) for p in pids))


def wait_for(condition, seconds=20):
    end = time.time() + seconds
    while not condition():
        assert time.time() < end, "timed out"
        time.sleep(0.1)


def _ps(pid, what):
    got = subprocess.run(["powershell", "-NoProfile", "-c",
                          f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').{what}"],
                         capture_output=True, text=True, check=False)
    return got.stdout.strip()


def alive(pid):
    return bool(_ps(pid, "ProcessId"))


def real_parent(pid):
    """The venv's python.exe is a launcher, so the parent is not the process the test started."""
    return int(_ps(pid, "ParentProcessId"))


def test_pms_15_isolation_workers_dying_while_a_job_is_handed_out():
    """Seen on the first real run: the whole search ended because the pool broke between two hand-outs."""
    jobs = [("fine", str(i)) for i in range(6)]
    supply, killed = iter(jobs), []

    def next_job():
        job = next(supply, None)
        if job == ("fine", "3") and not killed:
            for p in multiprocessing.active_children():
                killed.append(p.pid)
                p.kill()
            time.sleep(1)
        return job

    done = [job for job, _, error in stream(work, next_job, 2) if not error]
    assert killed and sorted(done) == jobs
