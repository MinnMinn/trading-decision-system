"""What earlier trials teach the next ones: which parts tend to earn, and in which hours a method loses.

Discovery data only. A lesson is a proposal: the corrected method is a new trial that has to pass every check."""
import json

import numpy as np

from .data.mt5 import to_server
from .grammar import SpecError
from .instruments import INSTRUMENTS
from .methods.classic import KILLZONES, in_windows
from .methods.library import GRAMMAR

SURE = 50  # trades a trial needs before it teaches anything
PRIOR = 8  # trials' worth of doubt about every part


def review(trades):
    """{"killzone": {name: [trades, sum of R]}, "side": {...}}: where a method earned and where it lost."""
    minute = (to_server(trades.entry_ts.to_numpy()) // 60 - 7 * 60) % 1440  # broker clock is New York + 7 h
    r, side = trades.r.to_numpy(), trades.side.to_numpy()
    add = lambda mask: [int(mask.sum()), round(float(r[mask].sum()), 4)]  # noqa: E731
    return {"killzone": {name: add(in_windows(minute, name)) for name in KILLZONES},
            "side": {"long": add(side > 0), "short": add(side < 0)}}


def fixes(spec, seen, least):
    """The same method kept to the hours, or the direction, where it did better. Each keeps at least `least` trades."""
    n, total = (sum(x) for x in zip(*seen["side"].values(), strict=True))
    used, out = {f["block"] for f in spec["filters"]}, []
    for block, key in (("killzone", "name"), ("side", "only")):
        if block in used:
            continue
        for value, (count, earned) in seen[block].items():
            if least <= count < n and earned / count > max(0, total / n):
                try:
                    out.append(GRAMMAR.normal(spec | {"filters": [*spec["filters"], {"block": block, key: value}]}))
                except SpecError:  # no room for one more filter
                    pass
    return out


def _parts(spec):
    say = lambda x: json.dumps(x, sort_keys=True)  # noqa: E731
    yield "kind", INSTRUMENTS[spec["universe"][0]].kind
    yield from ((k, say(spec[k])) for k in ("tf", "stop", "target"))
    yield from (("exit." + k, say(v)) for k, v in spec["exit"].items())
    yield from ((("filter", say(f)) for f in spec["filters"]) if spec["filters"] else [("filter", "none")])


class Memory:
    """How often the parts of a setup were in a method that earned."""

    def __init__(self):
        self.parts, self.hours = {}, {}

    def add(self, data):
        m, spec = data.get("metrics") or {}, data["spec"]
        if m.get("trades", 0) < SURE:
            return
        block = spec["setup"]["block"]
        for key in [(), (block,), *((block, *p) for p in _parts(spec))]:
            had = self.parts.setdefault(key, [0, 0])
            had[0] += 1
            had[1] += m["expectancy"] > 0
        for name, (n, total) in (data.get("review") or {}).get("killzone", {}).items():
            had = self.hours.setdefault((name, INSTRUMENTS[spec["universe"][0]].kind), [0, 0.0])
            had[0] += n
            had[1] += total

    def _rate(self, key, doubt):
        n, won = self.parts.get(key, (0, 0))
        return (won + PRIOR * doubt) / (n + PRIOR)

    def score(self, spec):
        """The chance to earn that the parts suggest; a part never seen counts like its setup."""
        block = spec["setup"]["block"]
        base = self._rate((block,), self._rate((), 0.25))
        return float(np.mean([base, *(self._rate((block, *p), base) for p in _parts(spec))]))

    def by_hour(self):
        """{killzone: {kind of symbol: [trades, average R]}} over all methods tried."""
        out = {name: {} for name in KILLZONES}
        for (name, kind), (n, total) in self.hours.items():
            if n:
                out[name][kind] = [n, total / n]
        return out
