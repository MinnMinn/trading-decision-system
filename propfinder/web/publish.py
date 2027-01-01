"""The same page as a single file for Claude, with the data of this moment inside."""
import json
from pathlib import Path

from .server import PAGE
from .snapshot import combined

SPOT = '<script id="data" type="application/json"></script>'


def write_page(folder, now):
    """Returns the path. Nothing private is in it: the data is the same scrubbed document the local page reads."""
    data = json.dumps(combined(folder, now) | {"public": True}, ensure_ascii=False).replace("<", "\\u003c")
    page = PAGE.read_text("utf-8")
    assert page.count(SPOT) == 1
    out = Path(folder) / "page" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page.replace(SPOT, SPOT.replace("></", f">{data}</")), "utf-8")
    return out
