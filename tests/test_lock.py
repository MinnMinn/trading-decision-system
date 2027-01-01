import subprocess
import sys

from propfinder.lock import AlreadyRunning, single_instance


def _try_lock(path):
    code = (
        "import sys\nfrom propfinder.lock import AlreadyRunning, single_instance\n"
        "try:\n  with single_instance(sys.argv[1]): print('GOT')\n"
        "except AlreadyRunning: print('REFUSED')\n"
    )
    return subprocess.run([sys.executable, "-c", code, str(path)], capture_output=True, text=True).stdout.strip()


def test_pms_16_second_instance_is_refused(tmp_path):
    lock = tmp_path / "loop.lock"
    with single_instance(lock):
        assert _try_lock(lock) == "REFUSED"
    assert _try_lock(lock) == "GOT"


def test_pms_16_lock_is_released_when_the_owner_is_killed(tmp_path):
    lock = tmp_path / "loop.lock"
    code = (
        "import sys,time\nfrom propfinder.lock import single_instance\n"
        "with single_instance(sys.argv[1]):\n  print('READY', flush=True)\n  time.sleep(60)\n"
    )
    owner = subprocess.Popen([sys.executable, "-c", code, str(lock)], stdout=subprocess.PIPE, text=True)
    assert owner.stdout.readline().strip() == "READY"
    assert _try_lock(lock) == "REFUSED"
    owner.kill()
    owner.wait()
    assert _try_lock(lock) == "GOT"
    assert issubclass(AlreadyRunning, RuntimeError)
