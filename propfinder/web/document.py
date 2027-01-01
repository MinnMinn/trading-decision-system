"""The one document that both pages read, put together from the state files. Loads no numerical library, because the
web server is always in memory."""
import json
import re
import time
from pathlib import Path

LOST = 300  # seconds without a sign of life
_PRIVATE = {"money", "volume", "ticket", "login", "equity", "balance", "account"}
_PATHS = re.compile(r"[A-Za-z]:[\\/][^\s'\"]*|[\w.+-]+@[\w-]+\.[\w.]+|(?<!\w)/(?:home|Users)/[^\s'\"]*")


def _scrub(x):
    if isinstance(x, dict):
        return {k: _scrub(v) for k, v in x.items() if k not in _PRIVATE}
    if isinstance(x, list):
        return [_scrub(v) for v in x]
    return _PATHS.sub("…", x) if isinstance(x, str) else x


def _read(path):
    for _ in range(3):
        try:
            return json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            time.sleep(0.02)
    return None


def combined(folder, now):
    """The one document that both the local page and the Claude page read. Holds nothing private."""
    folder = Path(folder)
    status, live = _read(folder / "status.json") or {}, _read(folder / "live.json")
    if live:
        for m in live["methods"].values():
            m["source"] = "Lệnh giấy"
        for d in live["demo"]:
            d["source"] = "Demo"
    ideas = [{k: i.get(k) for k in ("at", "accepted", "reason", "why", "name")}
             for i in (_read(folder / "ideas.json") or {"log": []})["log"][-15:][::-1]]
    return _scrub({"served": now, "lost": now - status.get("at", 0) > LOST, "status": status, "live": live,
                   "live_lost": bool(live) and now - live["at"] > LOST, "ideas": ideas,
                   "research": _read(folder / "snapshot.json")})
