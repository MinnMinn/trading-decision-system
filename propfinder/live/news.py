"""No new entry around high-impact news. Without a current calendar there is no entry at all."""
import json
from datetime import datetime
from pathlib import Path

from ..data.fetch import fetch
from ..files import write_json
from ..instruments import INSTRUMENTS

URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
BUFFER = 600  # seconds before and after
MAX_AGE = 12 * 3600
_HARMLESS = {"Low", "Medium", "Holiday", "Non-Economic"}


def download():
    return fetch(URL, 2_000_000)


def _parse(body):
    """[(epoch, currency, impact, title)] or None when this is not a calendar."""
    try:
        rows = json.loads(body)
        events = [(int(datetime.fromisoformat(r["date"]).timestamp()), str(r["country"]), str(r["impact"]),
                   str(r["title"])[:80]) for r in rows]
    except (ValueError, KeyError, TypeError):
        return None
    return sorted(events) or None


class Calendar:
    def __init__(self, path, source=download):
        self.path, self.source = Path(path), source
        self.fetched, self.events = 0, []
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text("utf-8"))
                self.fetched, self.events = saved["fetched"], [tuple(e) for e in saved["events"]]
            except (ValueError, KeyError, TypeError):
                pass  # treated as having no calendar, which blocks entries

    def refresh(self, now):
        """Load the week. A failed download keeps the last good one, which then ages out."""
        try:
            events = _parse(self.source())
        except OSError:
            events = None
        if events:
            self.fetched, self.events = int(now), events
            write_json(self.path, {"fetched": self.fetched, "events": events})
        return bool(events)

    def _covers(self, now):
        first = self.events[0][0]
        sunday = first - ((first // 86400 + 4) % 7) * 86400
        return sunday - 86400 <= now < sunday // 86400 * 86400 + 8 * 86400

    def refuse(self, symbol, now):
        """Why no new position in `symbol` may be opened at `now`, or None."""
        if not self.events:
            return "không có lịch tin"
        if now - self.fetched > MAX_AGE:
            return "lịch tin đã cũ"
        if not self._covers(now):
            return "lịch tin không phủ tuần này"
        watched = {*INSTRUMENTS[symbol].currencies, "All"}
        for at, currency, impact, title in self.events:
            if abs(now - at) <= BUFFER and currency in watched and impact not in _HARMLESS:
                return f"gần tin mạnh: {currency} {title}"
        return None

    def upcoming(self, now, hours=24):
        return [e for e in self.events if now - BUFFER <= e[0] <= now + hours * 3600 and e[2] not in _HARMLESS]
