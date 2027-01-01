"""Account-level stops. Their state survives restarts, and an unreadable state means no trading."""
import json
from pathlib import Path

from ..data.mt5 import to_server
from ..files import write_json

DAILY, TOTAL, MAX_OPEN = 0.025, 0.08, 0.02
PHRASE = "TOI DONG Y BAT LAI"
_E = 1e-9


class Brakes:
    def __init__(self, path):
        self.path = Path(path)
        self.state, self.broken, self.seen = {}, False, None
        self._load()

    def _stamp(self):
        return self.path.stat().st_mtime_ns if self.path.exists() else None

    def _load(self):
        """Take in the file when another process, such as the release command, has written it."""
        stamp = self._stamp()
        if stamp is None or stamp == self.seen:
            return
        self.seen, self.broken = stamp, False
        try:
            self.state = json.loads(self.path.read_text("utf-8"))
            self.broken = not {"start", "day", "day_start", "day_hit", "total_hit"} <= set(self.state)
        except ValueError:
            self.broken = True

    def update(self, now, equity):
        """Tell the brakes what the account is worth now."""
        self._load()
        if self.broken:
            return
        day, s = int(to_server([now])[0] // 86400), dict(self.state)
        if not s:
            s = {"start": equity, "day": day, "day_start": equity, "day_hit": False, "total_hit": False}
        if day != s["day"]:
            s |= {"day": day, "day_start": equity, "day_hit": False}
        s["day_hit"] = s["day_hit"] or s["day_start"] - equity >= (DAILY - _E) * s["start"]
        s["total_hit"] = s["total_hit"] or s["start"] - equity >= (TOTAL - _E) * s["start"]
        if s != self.state:
            self.state = s
            write_json(self.path, s)
            self.seen = self._stamp()

    def refuse(self, new_risk, open_risk):
        """Why a new position must not be opened, or None. Risks are shares of equity."""
        if self.broken:
            return "không đọc được trạng thái phanh, cần người kiểm tra"
        if not self.state:
            return "chưa đọc được số dư tài khoản"
        if self.state["total_hit"]:
            return "đã chạm phanh lỗ tổng 8%, chờ người bật lại"
        if self.state["day_hit"]:
            return "đã chạm phanh lỗ ngày 2,5%, nghỉ tới ngày mai"
        if new_risk + open_risk > MAX_OPEN + _E:
            return "tổng rủi ro đang mở sẽ vượt 2%"
        return None

    def release(self, phrase, equity=None):
        """Reopen after the total brake. Only the command line asks for the phrase; no program supplies it."""
        if phrase != PHRASE:
            raise PermissionError("cần người gõ đúng câu xác nhận")
        self.broken = False
        self.state = {}
        self.path.unlink(missing_ok=True)
        if equity is not None:
            import time
            self.update(int(time.time()), equity)
