"""Append-only record of everything that was tried. Each line carries the hash of the line before it."""
import hashlib
import json
import os
import time
from pathlib import Path

from .gate import sealed_alpha


class Tampered(RuntimeError):
    """The file is not what this program wrote."""


class SealedError(RuntimeError):
    """The sealed data was already opened for this method."""


def _digest(record):
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Ledger:
    """One writer at a time; the loop's single-instance lock guarantees it."""

    def __init__(self, path, on_add=None):
        self.path = Path(path)
        self.head = self.path.with_suffix(".head")  # the newest line's number and hash: shows a shortened file
        self.on_add = on_add
        self.records, self.trials, self._opened = [], 0, {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self._load()

    def _load(self):
        raw = self.path.read_bytes()
        whole = raw[: raw.rfind(b"\n") + 1]
        if len(whole) < len(raw):  # a crash in the middle of a write; that line was never acknowledged
            with open(self.path, "r+b") as fh:
                fh.truncate(len(whole))
        previous = ""
        for number, line in enumerate(whole.decode("utf-8").splitlines()):
            try:
                record = json.loads(line)
                good = record["seq"] == number and record["prev"] == previous and record["hash"] == _digest(record)
            except (ValueError, KeyError, TypeError):
                good = False
            if not good:
                raise Tampered(f"{self.path.name} line {number + 1} was changed or removed")
            previous = record["hash"]
            self._index(record)
        if self.head.exists():
            seq, digest = self.head.read_text().split()
            if int(seq) >= len(self.records) or self.records[int(seq)]["hash"] != digest:
                raise Tampered(f"{self.path.name} is shorter than it was")
        elif self.records:
            raise Tampered(f"{self.head.name} is missing")

    def _index(self, record):
        self.records.append(record)
        if record["kind"] == "trial":
            self.trials += 1
        if record["kind"] == "sealed_open":
            self._opened[record["data"]["id"]] = record

    def add(self, kind, data):
        record = {"seq": len(self.records), "at": int(time.time()), "kind": kind, "data": data,
                  "prev": self.records[-1]["hash"] if self.records else ""}
        record = json.loads(json.dumps(record, ensure_ascii=False))  # what a reader will get back
        record["hash"] = _digest(record)
        with open(self.path, "ab") as fh:
            fh.write(json.dumps(record, ensure_ascii=False).encode() + b"\n")
            fh.flush()
            os.fsync(fh.fileno())
        tmp = self.head.with_suffix(".tmp")
        tmp.write_text(f"{record['seq']} {record['hash']}")
        os.replace(tmp, self.head)
        self._index(record)
        if self.on_add:
            self.on_add(record)
        return record

    def opened(self, id_):
        return id_ in self._opened

    def opening(self, id_):
        return self._opened[id_]["data"]

    def open_sealed(self, id_, members, fund=True, steady=False):
        """Spend one opening and return the luck the fund label may contain. Recorded before any sealed price is read.

        The two questions, fit for a challenge and steady, have separate allowances. That of `steady` starts anew with
        every setup that proves itself, which keeps the expected share of false ones on the list near one in ten."""
        if id_ in self._opened:
            self.add("sealed_refused", {"id": id_})
            raise SealedError(f"{id_}: sealed data was already opened once")
        spent = [r["data"] for r in self._opened.values()]
        alpha = sealed_alpha(1 + sum(d["alpha"] is not None for d in spent)) if fund else None
        data = {"id": id_, "members": members, "alpha": alpha}
        if steady:
            data["steady_alpha"] = sealed_alpha(1 + self._since_success())
        self.add("sealed_open", data)
        return alpha

    def _since_success(self):
        """Openings for steadiness after the last one that succeeded."""
        won = [r["seq"] for r in self.of_kind("sealed_result") if (r["data"].get("steady") or {}).get("passed")]
        return sum("steady_alpha" in r["data"] and r["seq"] > max(won, default=-1) for r in self._opened.values())

    def of_kind(self, *kinds):
        return [r for r in self.records if r["kind"] in kinds]
