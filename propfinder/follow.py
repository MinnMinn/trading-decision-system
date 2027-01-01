"""Decides what is watched on new prices, and writes down what each method promises before it starts."""
from .instruments import EXECUTABLE
from .live.decay import expectation
from .methods.library import GRAMMAR
from .methods.orderflow import INSIDE_BARS
from .pipeline import seed_of


def follow_list(pipe):
    """One entry per method that held up on confirmation data. Only a method labelled ĐẠT may trade on demo."""
    ledger = pipe.ledger
    written = {r["data"]["id"]: r["data"] for r in ledger.of_kind("follow")}
    labels = {r["data"]["id"]: r["data"]["label"] for r in ledger.of_kind("sealed_result")}
    books = {r["data"]["id"]: r["data"]["members"] for r in ledger.of_kind("book") if ledger.opened(r["data"]["id"])}
    steady, out = set(pipe.proven()), []
    for r in [r for r in ledger.of_kind("confirm", "book") if r["kind"] == "book" or r["data"]["passed"]]:
        id_ = r["data"]["id"]
        if r["kind"] == "book" and id_ not in books and id_ not in pipe.waiting():
            continue
        specs = [pipe.specs[i] for i in pipe.members(id_)]
        if id_ not in written:
            promise = {"id": id_, "start": int(r["at"]), "risk": r["data"]["plan"]["risk"],
                       "expected": expectation(pipe.trades(id_, "confirmation"), seed_of(id_))}
            ledger.add("follow", promise)
            written[id_] = promise
        tradable = all(s in EXECUTABLE for spec in specs for s in GRAMMAR.symbols(spec))
        late = any(spec["setup"]["block"] in INSIDE_BARS for spec in specs)
        label = labels.get(id_, "Ứng viên")
        if id_ in steady and label != "ĐẠT":
            label = "Ổn định"
        out.append({**written[id_], "specs": specs, "label": label, "late": late,
                    "demo": label == "ĐẠT" and tradable and not late})
    return out


