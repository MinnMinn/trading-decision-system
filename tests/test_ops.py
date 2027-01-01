import subprocess
import sys
import uuid
from pathlib import Path

import pytest

OPS = Path(__file__).resolve().parents[1] / "ops"
pytestmark = pytest.mark.skipif(sys.platform != "win32" or not (OPS.parent / ".venv/Scripts/pythonw.exe").exists(),
                                reason="needs Windows and the installed environment")


def powershell(*args):
    got = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", *args], capture_output=True, text=True,
                         check=False)
    assert got.returncode == 0, got.stderr
    return got.stdout


def tasks():
    return sorted(powershell("-Command", "Get-ScheduledTask -TaskPath '\\' | ForEach-Object TaskName").split("\n"))


def test_pms_33_install_twice_then_remove_leaves_the_machine_as_it_was():
    name, before = f"PropFinderTest-{uuid.uuid4().hex[:8]}", tasks()
    try:
        for _ in range(2):
            powershell("-File", str(OPS / "install.ps1"), "-Name", name, "-NoStart")
        now = tasks()
        assert now.count(name) == 1 and [t for t in now if t != name] == before
        shown = powershell("-Command", f"(Get-ScheduledTask -TaskName '{name}').Actions | ForEach-Object Arguments")
        assert shown.strip() == "-m propfinder run"
    finally:
        powershell("-File", str(OPS / "uninstall.ps1"), "-Name", name)
    assert tasks() == before
    powershell("-File", str(OPS / "uninstall.ps1"), "-Name", name)  # nothing to remove is not an error
