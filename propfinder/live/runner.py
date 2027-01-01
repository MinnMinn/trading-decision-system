"""Follows chosen methods on new prices: paper for every candidate, demo orders for those that passed."""
import json
import logging
import time
from collections import deque
from pathlib import Path

import pandas as pd

from ..files import write_json
from ..methods.library import GRAMMAR
from .decay import judge
from .executor import symbols_in_use
from .paper import Paper, signals_now

log = logging.getLogger(__name__)
SETTLE = 3  # seconds after a bar's end before its prices are final
PAPER_EVERY = 1800
SHOWN = 400  # closed paper trades per method kept for the page


class Runner:
    def __init__(self, folder, market, executor=None, describe=None):
        """`describe(now)` adds facts about the account and the news to the state file."""
        self.folder, self.market, self.executor = Path(folder), market, executor
        self.describe = describe or (lambda now: {})
        self.paper, self.errors = Paper(market, folder), deque(maxlen=30)
        self.bar, self.paper_at, self.plan = 0, 0, []

    def problem(self, text):
        log.error(text)
        if not self.errors or self.errors[-1]["text"] != text[:300]:
            self.errors.append({"at": int(time.time()), "text": text[:300]})

    def _guard(self, where, step):
        try:
            return step()
        except Exception as e:  # one broken symbol or a lost connection must not stop the rest
            self.problem(f"{where}: {type(e).__name__}: {e}")
            return None

    def step(self, now):
        """Call every second or two."""
        began = time.monotonic()
        clock = lambda: now + time.monotonic() - began  # noqa: E731
        closed = (now - SETTLE) // 300 * 300
        if closed > self.bar:
            self.bar = closed
            self._new_bar(closed, clock)
        if self.executor:
            self._guard("Lệnh demo", lambda: self.executor.watch(now, self._bars()))
        if closed - self.paper_at >= PAPER_EVERY:
            self.paper_at = closed
            self._paper(closed)
        self._guard("Ghi trạng thái", lambda: self._write(now))

    def _read_plan(self):
        path = self.folder / "follow.json"
        if path.exists():
            self.plan = json.loads(path.read_text("utf-8"))
        for f in self.plan:
            self.paper.follow(f["id"], f["specs"], f["start"])

    def _demo(self):
        active = set(self.paper.active())
        return [f for f in self.plan if f["demo"] and f["id"] in active]

    def _bars(self):
        wanted = {s for f in self._demo() for spec in f["specs"] for s in spec["universe"]}
        got = {s: self._guard(s, lambda s=s: self.market.series(s, self.bar).bars.iloc[-3000:])
               for s in wanted | symbols_in_use(self.executor.trades())}
        return {s: bars for s, bars in got.items() if bars is not None}

    def _new_bar(self, closed, clock):
        self._guard("Danh sách theo dõi", self._read_plan)
        if not self.executor:
            return
        ready = {}
        for f in self._demo():
            for spec in f["specs"]:
                for symbol in GRAMMAR.symbols(spec):
                    if symbol not in ready:
                        ready[symbol] = self._guard(symbol, lambda s=symbol: self.market.refresh(s, closed))
                for symbol in spec["universe"]:
                    if not ready[symbol]:
                        continue  # without the newest bar there is no decision
                    one = {**spec, "universe": [symbol]}
                    for wish in self._guard(symbol, lambda o=one: signals_now(self.market, o, closed)) or ():
                        self._guard(symbol, lambda w=wish, r=f["risk"]: self.executor.submit(w, r, closed, clock()))
        for symbol in symbols_in_use(self.executor.trades()) - set(ready):  # a stopped method's position
            self._guard(symbol, lambda s=symbol: self.market.refresh(s, closed))

    def _demo_closed(self, f):
        """The closed demo trades of one followed method or book, in order."""
        ids = {GRAMMAR.method_id(spec) for spec in f["specs"]}
        rows = [t for t in (self.executor.trades() if self.executor else ())
                if t["state"] == "closed" and t["method"] in ids and t["decided"] >= f["start"]]
        return pd.DataFrame({"r": [t["r"] for t in sorted(rows, key=lambda t: t["closed"])]})

    def _paper(self, closed):
        for symbol in {s for i in self.paper.active() for spec in self.paper.book[i]["specs"] for s in GRAMMAR.symbols(spec)}:
            self._guard(symbol, lambda s=symbol: self.market.refresh(s, closed))
        self._guard("Lệnh giấy", lambda: self.paper.update(closed))
        for f in self.plan:
            if f["id"] in self.paper.active():
                for source, trades in (("Lệnh giấy", lambda f: self.paper.closed(f["id"])),
                                       ("Lệnh demo", self._demo_closed)):
                    reason = self._guard(f["id"], lambda t=trades, f=f: judge(t(f), f["expected"]))
                    if reason:
                        self.paper.stop(f["id"], f"{source}: {reason}", closed)
                        break

    def _write(self, now):
        methods = {}
        for f in self.plan:
            t = self.paper.closed(f["id"])
            rows = t.iloc[-SHOWN:][["symbol", "side", "entry_ts", "exit_ts", "entry", "stop", "exit", "r", "reason"]]
            going = self.paper.open(f["id"])
            methods[f["id"]] = {
                "label": f["label"], "demo": f["demo"], "late": f.get("late", False), "start": f["start"], "risk": f["risk"],
                "expected": f["expected"]["mean"], "stopped": self.paper.book[f["id"]]["stopped"],
                "paper": rows.to_dict("records"),
                "open": going[["symbol", "side", "entry_ts", "entry", "stop", "r"]].to_dict("records")}
        write_json(self.folder / "live.json", {
            "at": now, "bar": self.bar, "methods": methods, "errors": list(self.errors),
            "demo": self.executor.trades()[:SHOWN] if self.executor else [], **self.describe(now)})
