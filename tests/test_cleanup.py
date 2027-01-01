import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GONE = ("scripts", "integrations", "config", "mock", "knowledge", "trades", "data/live", ".goal", ".playwright-mcp",
        "docs/adr", "docs/architecture", "docs/audits", "docs/backtests", "docs/experiments", "docs/plans",
        ".claude/agents", ".claude/commands", ".claude/skills")
# The Git tree of data/history as it was before the old system was removed: it changes with any byte of any file.
HISTORY = "0c1e9a66821456c0b1a3c7f8552da031da40d987"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout


def tracked():
    return [f for f in git("ls-files").splitlines() if (ROOT / f).is_file()]


def test_pms_31_old_removed():
    files = tracked()
    assert [f for f in files if f.startswith(tuple(g + "/" for g in GONE))] == []
    pointer = re.compile(r"(?<![\w/.-])(?:" + "|".join(re.escape(g) for g in GONE) + r")/[\w.*-]")
    for f in files:
        # The spec tells what was removed, this file names it, and the price history is left exactly as it was.
        if f.startswith(("data/history/", "docs/specs/prop-method-search/")) or f == "tests/test_cleanup.py":
            continue
        found = pointer.search((ROOT / f).read_text("utf-8", errors="replace"))
        assert not found, f"{f} still points at {found[0]}"


def test_pms_31_one_door_for_orders():
    senders = [f for f in tracked() if f.endswith((".py", ".sh", ".ps1", ".mq5")) and not f.startswith("tests/")
               and "order_send" in (ROOT / f).read_text("utf-8")]
    assert senders == ["propfinder/live/broker.py"]


def test_pms_31_price_history_untouched():
    assert git("rev-parse", "HEAD:data/history").strip() == HISTORY
    assert git("status", "--porcelain", "--", "data/history") == ""


def test_rules_fit_one_page():
    assert len((ROOT / "CLAUDE.md").read_text("utf-8").splitlines()) <= 45
