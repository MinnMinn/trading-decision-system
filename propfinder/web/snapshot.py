"""What the page shows, as plain data. Every label is derived here from the ledger; the page only draws."""
import time
from functools import lru_cache

import numpy as np

from .. import gate
from ..funds import PROGRAMS
from ..methods import classic
from ..methods.library import GRAMMAR
from ..stats import curve
from .words import FAMILIES, KILLZONES, SETUPS, describe, style

LAYERS = {"discovery": "Dữ liệu tìm kiếm", "confirmation": "Dữ liệu kiểm tra lại", "sealed": "Dữ liệu niêm phong"}
SHOWN, DOTS, EXAMPLES = 60, 2500, 4
_ORDER = {"ĐẠT": 0, "Ổn định": 1, "Ứng viên": 2, "Trượt": 3}
_STEP = {"5m": 300, "15m": 900, "30m": 1800, "1h": 3600}


def _round(x, digits=4):
    if isinstance(x, dict):
        return {k: _round(v, digits) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_round(v, digits) for v in x]
    return float(f"{x:.{digits + 2}g}") if isinstance(x, float) else x


def _candles(market, spec, trade):
    """Prices around one trade in the method's own timeframe."""
    step = _STEP[spec["tf"]]
    first, last = int(trade["entry_ts"]) - 45 * step, int(trade["exit_ts"]) + 12 * step
    b = market.series(trade["symbol"], last).bars
    b = b[(b.ts >= first // step * step) & (b.ts < last)]
    g = b.groupby(b.ts // step * step)
    c = g.agg(o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last")).iloc[-160:]
    return [[int(t), *(float(f"{v:.6g}") for v in row)] for t, row in zip(c.index, c.to_numpy(), strict=True)]


class _Details:
    """Curves and example trades never change once written, so they are built once."""

    def __init__(self, pipe):
        self.pipe = pipe
        self.layer = lru_cache(400)(self._layer)
        self.examples = lru_cache(200)(self._examples)

    def _layer(self, id_, layer):
        t = self.pipe.trades(id_, layer)
        line = curve(t, 160)
        return [[int(a), round(float(b), 2)] for a, b in zip(line.ts, line.r, strict=True)]

    def _examples(self, id_, layer):
        out = []
        for row in self.pipe.trades(id_, layer).iloc[-EXAMPLES:].to_dict("records"):
            spec = self.pipe.specs[row.get("method", id_)]
            rr = spec["target"].get("rr")
            target = row["entry"] + rr * (row["entry"] - row["stop"]) if rr else None
            out.append({"symbol": row["symbol"], "side": int(row["side"]), "entry_ts": int(row["entry_ts"]),
                        "exit_ts": int(row["exit_ts"]), "entry": row["entry"], "stop": row["stop"], "exit": row["exit"],
                        "target": target, "r": round(row["r"], 2), "reason": row["reason"], "tf": spec["tf"],
                        "bars": _candles(self.pipe.market, spec, row)})
        return out


def _details(pipe):
    if not hasattr(pipe, "page_details"):
        pipe.page_details = _Details(pipe)
    return pipe.page_details


def _method(pipe, id_, found):
    """One row of the ranking with everything its detail view needs."""
    members, details = pipe.members(id_), _details(pipe)
    specs = [pipe.specs[i] for i in members]
    layers = []
    for layer in LAYERS:
        if layer in found:
            layers.append({"layer": layer, "name": LAYERS[layer], "source": "Backtest", "metrics": found[layer]["metrics"],
                           "curve": details.layer(id_, layer)})
    sealed, confirm = found.get("sealed"), found["confirmation"]
    if sealed:
        label, reasons = ("ĐẠT", []) if sealed["label"] == "ĐẠT" else ("Trượt", sealed["reasons"])
        if label == "Trượt" and (sealed.get("steady") or {}).get("passed"):
            label, reasons = "Ổn định", []
        elif sealed.get("steady") and sealed["alpha"] is None:  # opened for steadiness only
            reasons = sealed["steady"]["reasons"]
    elif "plan" in confirm:
        label, reasons = "Ứng viên", []
    else:
        label = "Trượt"
        reasons = ["có lãi trên dữ liệu tìm kiếm nhưng không lặp lại được trên dữ liệu kiểm tra, nên nhiều khả năng là may"]
    plan = confirm.get("plan") or {}
    chances = sealed or plan
    name, text = describe(specs[0]) if len(specs) == 1 else (
        f"Bộ {len(specs)} phương pháp", "Chạy cùng lúc nhiều phương pháp kiếm tiền ở những thời điểm khác nhau: "
        + ", ".join(sorted({describe(s)[0] for s in specs})) + ".")
    return {"id": id_, "name": name, "text": text, "label": label, "reasons": reasons, "families": sorted(
                {FAMILIES[GRAMMAR.family(s)] for s in specs}), "style": " + ".join(sorted({style(s) for s in specs})),
            "symbols": sorted({x for s in specs for x in s["universe"]}), "tf": sorted({s["tf"] for s in specs}),
            "layers": layers, "program": PROGRAMS[chances["program"]].title if chances else None,
            "risk": chances.get("risk"), "full": chances.get("full"), "half": chances.get("half"),
            "programs": [{"name": PROGRAMS[k].title, **v} for k, v in (chances.get("programs") or {}).items()],
            "examples": details.examples(id_, layers[-1]["layer"]), "waiting": id_ in pipe.waiting() and not sealed}


def _merit(m):
    last = m["layers"][-1]["metrics"]
    return _ORDER[m["label"]], -((m["half"] or {}).get("passed") or 0), -(last.get("sharpe") or 0)


def _setups(pipe, trials):
    """How each kind of setup does over all its versions, on discovery data, strongest first."""
    proven = {pipe.specs[i]["setup"]["block"] for i in pipe.proven()}
    count = {b: sum(pipe.specs[i]["setup"]["block"] == b for i in pipe.proven()) for b in proven}
    out = []
    for block, (name, _) in SETUPS.items():
        mine = [t for t in trials if t["spec"]["setup"]["block"] == block]
        sure = [t["metrics"]["expectancy"] for t in mine if (t.get("metrics") or {}).get("trades", 0) >= 50]
        out.append({"name": name, "family": FAMILIES[GRAMMAR.setups[block].family], "tried": len(mine),
                    "winning": sum(e > 0 for e in sure) / len(sure) if sure else 0.0,
                    "mean": float(np.mean(sure)) if sure else None,
                    "discovery": sum(t["passed"] for t in mine),
                    "confirm": sum(t["id"] in pipe.confirmed for t in mine), "steady": count.get(block, 0)})
    return sorted(out, key=lambda s: (-s["steady"], -s["confirm"], -s["winning"], -s["tried"]))


def _goal(pipe):
    results = {r["data"]["id"]: r["data"]["steady"] for r in pipe.ledger.of_kind("sealed_result")
               if r["data"].get("steady")}
    return {"need": gate.GOAL, "found": len(pipe.proven()), "judged": len(results), "setups": [
        {"id": i, "name": describe(pipe.specs[i])[0], "symbols": pipe.specs[i]["universe"],
         "years": [[y, total] for y, _, total in results[i]["years"]]} for i in pipe.proven()]}


def _hours(pipe):
    """Average result per trade in each time window, over every method tried."""
    clock = lambda m: f"{m // 60:02d}:{m % 60:02d}"  # noqa: E731
    return [{"id": k, "name": KILLZONES[k], "cells": cells,
             "when": ", ".join(f"{clock(a)}-{clock(b)}" for a, b in classic.KILLZONES[k])}
            for k, cells in pipe.memory.by_hour().items()]


def research(pipe):
    """Everything known from the ledger."""
    ledger = pipe.ledger
    trials = [r["data"] for r in ledger.of_kind("trial")]
    found = {}
    for kind, layer in (("trial", "discovery"), ("confirm", "confirmation"), ("book", "confirmation"),
                        ("sealed_result", "sealed")):
        for r in ledger.of_kind(kind):
            if kind != "trial" or r["data"]["passed"]:
                found.setdefault(r["data"]["id"], {})[layer] = r["data"]
    done = {i: f for i, f in found.items() if "confirmation" in f}
    weight = lambda i: ("sealed" in done[i], "plan" in done[i]["confirmation"],  # noqa: E731
                        done[i]["confirmation"]["metrics"].get("sharpe") or 0)
    methods = sorted((_method(pipe, i, done[i]) for i in sorted(done, key=weight, reverse=True)[:SHOWN]), key=_merit)
    families = []
    for key, name in FAMILIES.items():
        mine = [t for t in trials if t["family"] == key]
        ids = {t["id"] for t in mine}
        families.append({"name": name, "tried": len(mine), "discovery": sum(t["passed"] for t in mine),
                         "confirm": len(ids & pipe.confirmed),
                         "passed": sum(f["sealed"]["label"] == "ĐẠT" for i, f in done.items() if i in ids and "sealed" in f)})
    sure = [t for t in trials if (t.get("metrics") or {}).get("trades", 0) >= 50]
    names = list(FAMILIES)
    dots = [[names.index(t["family"]), t["metrics"]["trades"], round(t["metrics"]["expectancy"], 3),
             2 if t["id"] in pipe.confirmed else int(t["passed"])] for t in sure]
    if len(dots) > DOTS:
        plain = [d for d in dots if not d[3]]
        keep = np.linspace(0, len(plain) - 1, DOTS).astype(int)
        dots = [plain[i] for i in keep] + [d for d in dots if d[3]]
    results = ledger.of_kind("sealed_result")
    return _round({
        "made": int(time.time()), "goal": _goal(pipe), "hours": _hours(pipe), "setups": _setups(pipe, trials), "families": families, "methods": methods, "dots": dots,
        "funnel": {"tried": len(trials), "discovery": sum(t["passed"] for t in trials),
                   "confirm": len(pipe.confirmed), "sealed": len(results),
                   "passed": sum(r["data"]["label"] == "ĐẠT" for r in results)},
        "losing": sum(d["metrics"]["expectancy"] <= 0 for d in sure), "judged": len(sure),
        "alpha": gate.confirm_alpha(ledger.trials),
        "recent": [{"at": r["at"], "name": describe(r["data"]["spec"])[0], "family": FAMILIES[r["data"]["family"]],
                    "symbols": r["data"]["spec"]["universe"], "tf": r["data"]["spec"]["tf"], "passed": r["data"]["passed"],
                    "expectancy": (r["data"].get("metrics") or {}).get("expectancy"),
                    "trades": (r["data"].get("metrics") or {}).get("trades")} for r in ledger.of_kind("trial")[-12:]][::-1]})
