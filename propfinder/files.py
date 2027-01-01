"""Files that other processes read while they are being written."""
import json
import os
import time
from pathlib import Path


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
