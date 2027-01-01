"""Discovery, confirmation, sealed: one method at a time, every step written to the ledger before the next begins."""
import logging
import math
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from . import gate
from .book import assemble, best_plan, book_id, correlation, merge
from .files import replace
from .funds import PROGRAMS, challenge
from .lessons import Memory, review
from .methods import library
from .methods.library import GRAMMAR
from .stats import edge_p, metrics, years
from .workers import attempt

log = logging.getLogger(__name__)
MIN_DISCOVERY, MIN_CONFIRM = 150, 40
DISCOVERY_P = 0.02
DEPTH = 24  # versions of a setup that are tried before its best one is confirmed
MAX_LOOKS = 2  # confirmations per setup, or its best version would be picked on confirmation data
EXPLORE = 6  # versions of a setup that shows no promise
PROMISING_P = 0.1
COPY = 0.5  # correlation of daily results from which two setups count as one
BOOK_STEP = 0.05  # a new book is opened only if it promises clearly more than every book opened before


@lru_cache
def code_version():
    got = subprocess.run(["git", "describe", "--always", "--dirty"], capture_output=True, text=True,
                         cwd=Path(__file__).parent, check=False)
    return got.stdout.strip() or "unknown"


def _clean(x):
    """JSON has no NaN."""
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return None if isinstance(x, float) and not math.isfinite(x) else x


def _plan(trades, seed, start, end):
    program, risk, full, half = best_plan(trades, seed, start, end)
    everywhere = {k: challenge(trades, p, risk, seed, start, end)._asdict() for k, p in PROGRAMS.items()}
    return _clean({"program": program, "risk": risk, "full": full._asdict(), "half": half._asdict(),
                   "programs": everywhere})


def cluster(spec):
    """What makes a setup: the pattern and the symbols. Everything else is a version of it."""
    return spec["setup"]["block"], tuple(spec["universe"])


def seed_of(id_):
    return int(id_.removeprefix("book-")[:8], 16)


def layer_trades(spec, market, layer):
    """(trades of every symbol, start, end) in one layer. Reads no price at or after the layer's end."""
    parts, start, end = [], 0, 0
    for symbol in spec["universe"]:
        start, end = getattr(market.split(symbol), layer)
        end = end or market.now
        if len(market.series(symbol, end).bars) < 300:
            continue
        series, ctx = market.context(symbol, spec["tf"], end)
        if len(ctx) < 300:
            continue
        t = library.trades(spec, series.bars, series.costs, ctx=ctx, start=start)
        parts.append(t[t.reason != "end"].assign(symbol=symbol))
    if not parts:
        return pd.DataFrame(columns=["entry_ts", "exit_ts", "side", "r", "mae", "symbol"]), start, end
    return pd.concat(parts).sort_values(["entry_ts", "symbol"], ignore_index=True), start, end


def discover(spec, market):
    """The discovery result as it will be recorded, and its trades."""
    id_ = GRAMMAR.method_id(spec)
    t, _, end = layer_trades(spec, market, "discovery")
    m = metrics(t, seed_of(id_))
    half = len(t) // 2
    steady = half > 0 and t.r.iloc[:half].mean() > 0 and t.r.iloc[half:].mean() > 0
    good = m["trades"] >= MIN_DISCOVERY and m["p"] <= DISCOVERY_P and steady
    return {"id": id_, "family": GRAMMAR.family(spec), "spec": spec, "metrics": _clean(m), "passed": bool(good),
            "data_hash": {s: market.data_hash(s, end) for s in GRAMMAR.symbols(spec)}, "end": end,
            "costs": {s: list(map(float, market.series(s, end).costs)) for s in spec["universe"]},
            "seed": seed_of(id_), "code": code_version(), "review": review(t)}, t


class Unstable(RuntimeError):
    """Repeated calculations would not agree."""


def agreed(f, market, same=lambda x: x, first=None):
    """A value that two calculations, each starting from the files, produced identically."""
    seen = [] if first is None else [first]
    for _ in range(6):
        market.forget()
        value = attempt(f)
        if any(same(value) == same(old) for old in seen):
            return value
        seen.append(value)
    raise Unstable("six calculations gave six answers")


def discover_checked(spec, market):
    """`discover`, where a pass has to be confirmed by a second calculation. Safe to run in a worker."""
    got = attempt(lambda: discover(spec, market))
    return agreed(lambda: discover(spec, market), market, lambda x: x[0], got) if got[0]["passed"] else got


class Replay(NamedTuple):
    equal: bool
    reason: str
    metrics: dict | None


def replay(record, market):
    """Recompute a recorded trial and compare every number."""
    old = record["data"]
    if {s: market.data_hash(s, old["end"]) for s in GRAMMAR.symbols(old["spec"])} != old["data_hash"]:
        return Replay(False, "dữ liệu giá hoặc chi phí đã khác lúc ghi", None)
    new = discover(old["spec"], market)[0]["metrics"]
    return Replay(new == old["metrics"], "" if new == old["metrics"] else "code cho con số khác", new)


class Pipeline:
    """Owns the ledger. `discover` may run elsewhere; everything that decides runs here."""

    def __init__(self, market, ledger, folder, patient=False):
        """`patient`: a setup is explored first and only its best version confirmed, by `ripen`."""
        self.market, self.ledger, self.folder = market, ledger, Path(folder) / "trades"
        self.patient, self.clusters, self._stuck = patient, {}, set()
        self.memory = Memory()
        self.folder.mkdir(parents=True, exist_ok=True)
        self.known = {r["data"]["id"] for r in ledger.of_kind("trial")}
        self.specs = {r["data"]["id"]: r["data"]["spec"] for r in ledger.of_kind("trial") if r["data"].get("passed")}
        self.confirmed = {r["data"]["id"] for r in ledger.of_kind("confirm") if r["data"]["passed"]}
        for r in ledger.of_kind("trial"):
            self._note(r["data"])
        self._judge_again()
        for r in ledger.of_kind("confirm"):
            self.looked(r["data"]["id"])

    # ---- setups and their versions ----
    def _note(self, data):
        c = self.clusters.setdefault(cluster(data["spec"]), {"tried": 0, "positive": 0, "near": [], "passes": {},
                                                             "looks": set()})
        m = data.get("metrics") or {}
        self.memory.add(data)
        c["tried"] += 1
        c["positive"] += (m.get("expectancy") or 0) > 0
        if data["passed"]:
            c["passes"][data["id"]] = m["p"]
        if m.get("trades", 0) >= 100 and m["p"] <= PROMISING_P:
            c["near"] = sorted([*c["near"], (m["p"], data["id"], data["spec"], data.get("review"))], key=lambda x: x[:2])[:5]

    def _judge_again(self):
        """Passes recorded under an earlier, easier rule compete by the rule of today. The ledger keeps what it says.

        One whose trades cannot be read any more is out: nothing can be said about it."""
        for c in self.clusters.values():
            for id_ in list(c["passes"]):
                try:
                    c["passes"][id_] = edge_p(self.trades(id_, "discovery"))
                except (OSError, ValueError, AttributeError) as e:
                    log.warning("the discovery trades of %s cannot be read: %s", id_, e)
                    c["passes"][id_] = 1.0
                if c["passes"][id_] > DISCOVERY_P:
                    del c["passes"][id_]

    def looked(self, id_):
        if id_ in self.specs:
            self.clusters[cluster(self.specs[id_])]["looks"].add(id_)

    def spent(self, spec, level):
        """Whether this setup has had its share of trials. `level` grows when every setup has."""
        c = self.clusters.get(cluster(spec))
        if c is None:
            return False
        room = DEPTH * 4 * MAX_LOOKS if c["near"] else EXPLORE
        return len(c["looks"]) >= MAX_LOOKS or c["tried"] >= room * level

    def ripen(self):
        """Confirm the best version of each setup that has been explored far enough. Decided on discovery data only.

        One that fails to run is left alone until the next start, and reported once the others had their turn."""
        problem = None
        for c in self.clusters.values():
            looks = len(c["looks"])
            if looks >= MAX_LOOKS or c["tried"] < DEPTH * (4 if looks else 1) or c["positive"] < c["tried"] / 2:
                continue  # a lone winner among losing versions is luck
            fresh = [(p, i) for i, p in c["passes"].items() if i not in c["looks"]]
            if not fresh or min(fresh)[1] in self._stuck:
                continue
            try:
                self.confirm(min(fresh)[1])
            except Exception as e:
                self._stuck.add(min(fresh)[1])
                problem = e
        if problem:
            raise problem

    def run(self, spec):
        """All the way for one method. A method already tried is not tried again."""
        if GRAMMAR.method_id(spec) in self.known:
            return
        try:
            got = discover_checked(spec, self.market)
        except Exception as e:  # recorded as a failed attempt; the search goes on
            self.failed(spec, e)
            return
        self.take(*got)

    def take(self, result, trades):
        """Record a discovery result, then confirm it if it earned that."""
        id_ = result["id"]
        if id_ in self.known:
            return
        if result["passed"]:
            self._save(id_, "discovery", trades)
        self.ledger.add("trial", result)
        self.known.add(id_)
        self._note(result)
        if result["passed"]:
            self.specs[id_] = result["spec"]
            if not self.patient:
                self.confirm(id_)

    def failed(self, spec, error):
        """An attempt that crashed still counts as an attempt."""
        id_ = GRAMMAR.method_id(spec)
        data = {"id": id_, "family": GRAMMAR.family(spec), "spec": spec, "passed": False,
                "error": f"{type(error).__name__}: {error}"[:300]}
        self.ledger.add("trial", data)
        self._note(data)
        self.known.add(id_)

    def unfinished(self):
        """Methods whose discovery passed just before a crash, so their confirmation never ran."""
        if self.patient:
            return []  # `ripen` chooses
        done = {r["data"]["id"] for r in self.ledger.of_kind("confirm")}
        return [i for i in self.specs if i not in done]

    def confirm(self, id_):
        alpha = gate.confirm_alpha(self.ledger.trials)

        def work():
            t, start, end = layer_trades(self.specs[id_], self.market, "confirmation")
            m = metrics(t, seed_of(id_))
            good = m["trades"] >= MIN_CONFIRM and m["p"] <= alpha
            data = {"id": id_, "metrics": _clean(m), "alpha": alpha, "passed": bool(good)}
            return data | ({"plan": _plan(t, seed_of(id_), start, end)} if good else {}), t

        data, t = agreed(work, self.market, lambda x: x[0])
        good = data["passed"]
        self._save(id_, "confirmation", t)
        self.ledger.add("confirm", data)
        self.looked(id_)
        if good:
            self.confirmed.add(id_)
            self._maybe_open(id_, [id_], data["plan"])

    def plan(self, id_):
        for r in reversed(self.ledger.of_kind("confirm", "book")):
            if r["data"]["id"] == id_:
                return r["data"]["plan"]
        raise KeyError(id_)

    def members(self, id_):
        """The single methods behind a method or a book."""
        for r in self.ledger.of_kind("book"):
            if r["data"]["id"] == id_:
                return r["data"]["members"]
        return [id_]

    def proven(self):
        """The steady setups found so far. No two of them are copies."""
        return [r["data"]["id"] for r in self.ledger.of_kind("sealed_result")
                if (r["data"].get("steady") or {}).get("passed")]

    def _history(self, id_, *more):
        return pd.concat([self.trades(id_, "discovery"), self.trades(id_, "confirmation"), *more], ignore_index=True)

    def _looks_steady(self, id_):
        """Whether discovery and confirmation data leave room for the verdict, and no proven setup earns alike."""
        mine = self._history(id_)
        share, count = gate.years_won(years(mine))
        alike = [1.0 if cluster(self.specs[i]) == cluster(self.specs[id_]) else correlation(mine, self._history(i))
                 for i in self.proven() if i != id_]
        # The sealed years may add the last one or two that are missing.
        return share >= gate.YEARS_WON and count >= gate.MIN_YEARS - 2 and max(alike, default=0) < COPY

    def _maybe_open(self, id_, members, plan):
        """Spend a sealed opening only on something that already meets one of the bars on confirmation data."""
        full, half = plan["full"], plan["half"]
        promising = (full["passed"] >= gate.PASS_RATE and full["failed"] < gate.FAIL_RATE
                     and half["passed"] >= gate.HALF_EDGE_RATE)
        steady = members == [id_] and self._looks_steady(id_)
        if (promising or steady) and not self.ledger.opened(id_):
            self.try_sealed(id_, members, plan, promising, steady)

    def try_sealed(self, id_, members, plan, fund=True, steady=False):
        """Judge on sealed data. Too little of it yet: wait, and look at nothing but the number of trades."""
        parts = {i: layer_trades(self.specs[i], self.market, "sealed") for i in members}
        t = merge({i: p[0] for i, p in parts.items()})
        start, end = next(iter(parts.values()))[1:]
        if len(t) < gate.MIN_TRADES or end - start < gate.MIN_SPAN_DAYS * 86400:
            if id_ not in self.waiting():
                self.ledger.add("waiting", {"id": id_, "members": members, "since": start, "fund": bool(fund),
                                            "steady": bool(steady)})
            return None
        alpha = self.ledger.open_sealed(id_, members, fund, steady)
        return self.judge(id_, members, plan, alpha)

    def judge(self, id_, members, plan, alpha):
        """The one look at sealed prices that an opening pays for."""
        seed, risk, program = seed_of(id_), plan["risk"], PROGRAMS[plan["program"]]

        def work():
            parts = {i: layer_trades(self.specs[i], self.market, "sealed") for i in members}
            t = merge({i: p[0] for i, p in parts.items()})
            start, end = next(iter(parts.values()))[1:]
            m = metrics(t, seed) | {"span_days": (end - start) / 86400}
            full, half = (challenge(t, program, risk, seed, start, end, edge=e) for e in (1.0, 0.5))
            v = (gate.Verdict("TRƯỢT", ("chưa đủ mạnh để tự qua một bài thi quỹ",)) if alpha is None else
                 gate.verdict(m, full, half, alpha))
            everywhere = {k: challenge(t, p, risk, seed, start, end)._asdict() for k, p in PROGRAMS.items()}
            return _clean({"id": id_, "members": members, "label": v.label, "reasons": list(v.reasons), "metrics": m,
                           "alpha": alpha, "program": plan["program"], "risk": risk, "full": full._asdict(),
                           "half": half._asdict(), "programs": everywhere,
                           "steady": self._steady(id_, t, m)}), t

        data, t = agreed(work, self.market, lambda x: x[0])
        self._save(id_, "sealed", t)
        self.ledger.add("sealed_result", data)
        return data["label"]

    def _steady(self, id_, sealed, m):
        alpha = self.ledger.opening(id_).get("steady_alpha")
        if alpha is None:
            return None
        means = {k: float(self.trades(id_, k).r.mean()) for k in ("discovery", "confirmation")}
        by_year = years(self._history(id_, sealed))
        reasons = gate.steady(means | {"sealed": float(sealed.r.mean())}, by_year, m, alpha)
        return {"passed": not reasons, "reasons": list(reasons), "alpha": alpha, "years": by_year}

    def waiting(self):
        """Methods good enough to judge but still short of sealed data."""
        return {r["data"]["id"]: r["data"]["members"] for r in self.ledger.of_kind("waiting")
                if not self.ledger.opened(r["data"]["id"])}

    def retry_waiting(self):
        """Look again at methods that waited, and finish what a crash interrupted after a confirmation or an opening."""
        done = {r["data"]["id"] for r in self.ledger.of_kind("sealed_result")}
        for r in self.ledger.of_kind("sealed_open"):
            if r["data"]["id"] not in done:
                id_ = r["data"]["id"]
                self.judge(id_, r["data"]["members"], self.plan(id_), r["data"]["alpha"])
        # Every opening makes the next one harder, so the best on confirmation data goes first.
        luck = {r["data"]["id"]: r["data"]["metrics"]["p"] for r in self.ledger.of_kind("confirm")}
        for id_ in sorted(self.confirmed - set(self.waiting()), key=lambda i: (luck[i], i)):
            if not self.ledger.opened(id_):
                self._maybe_open(id_, [id_], self.plan(id_))
        asked = {r["data"]["id"]: r["data"] for r in self.ledger.of_kind("waiting")}
        for id_, members in self.waiting().items():
            fund = asked[id_].get("fund", True)
            steady = asked[id_].get("steady", False) and self._looks_steady(id_)
            if fund or steady:
                self.try_sealed(id_, members, self.plan(id_), fund, steady)

    def assemble_books(self):
        """Build the best combination per group of symbols that share the same data layers."""
        groups = {}
        for i in sorted(self.confirmed):
            groups.setdefault(self.market.split(self.specs[i]["universe"][0]), []).append(i)
        for layers, ids in groups.items():
            if len(ids) < 2:
                continue
            pool = {i: self.trades(i, "confirmation") for i in ids}
            members = agreed(lambda pool=pool: assemble(pool), self.market)
            id_ = book_id(members)
            if len(members) < 2 or any(r["data"]["id"] == id_ for r in self.ledger.of_kind("book")):
                continue
            t = merge({i: pool[i] for i in members})
            plan = agreed(lambda t=t, i=id_, c=layers.confirmation: _plan(t, seed_of(i), *c), self.market)
            before = [r["data"]["plan"]["half"]["passed"] for r in self.ledger.of_kind("book")
                      if self.ledger.opened(r["data"]["id"]) and r["data"]["group"] == repr(layers)]
            self.ledger.add("book", {"id": id_, "members": members, "plan": plan, "group": repr(layers),
                                     "metrics": _clean(metrics(t, seed_of(id_)))})
            self._save(id_, "confirmation", t)
            if not before or plan["half"]["passed"] >= max(before) + BOOK_STEP:
                self._maybe_open(id_, members, plan)

    def _save(self, id_, layer, trades):
        path = self.folder / f"{id_}.{layer}.json"
        tmp = path.with_suffix(".tmp")
        trades.to_json(tmp, orient="columns", double_precision=10)
        replace(tmp, path)

    def trades(self, id_, layer):
        return pd.read_json(self.folder / f"{id_}.{layer}.json", orient="columns")
