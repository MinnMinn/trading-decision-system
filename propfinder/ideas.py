"""Once an hour, asks Claude for new combinations of the tested blocks. Claude gets no tools and returns data only;
every idea passes the same check as any other method and counts as a trial."""
import json
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .files import write_json
from .grammar import EXIT, MAX_FILTERS, STOPS, TARGETS, TIMEFRAMES, UNIVERSES, SpecError
from .methods.library import GRAMMAR
from .web.words import describe

EVERY, PER_HOUR, LOG = 3600, 3, 60
MODEL, BUDGET, TIMEOUT = "claude-sonnet-5-5", "0.20", 300
_BLOCK = {"type": "object", "properties": {"block": {"type": "string"}}, "required": ["block"]}
_KIND = {"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]}
SCHEMA = {
    "type": "object", "required": ["ideas"], "additionalProperties": False,
    "properties": {"ideas": {"type": "array", "items": {
        "type": "object", "required": ["why", "spec"], "additionalProperties": False,
        "properties": {"why": {"type": "string"}, "spec": {
            "type": "object", "required": ["tf", "universe", "setup", "stop", "target"], "additionalProperties": False,
            "properties": {"tf": {"type": "string", "enum": list(TIMEFRAMES)},
                           "universe": {"type": "array", "items": {"type": "string"}},
                           "setup": _BLOCK, "filters": {"type": "array", "items": _BLOCK},
                           "stop": _KIND, "target": _KIND, "exit": {"type": "object"}}}}}}}}


def command(program):
    return [program, "-p", "--model", MODEL, "--tools", "", "--strict-mcp-config", "--safe-mode",
            "--setting-sources", "", "--no-session-persistence", "--max-budget-usd", BUDGET,
            "--output-format", "json", "--json-schema", json.dumps(SCHEMA)]


def ask(text):
    """Claude's ideas, or an exception."""
    program = shutil.which("claude")
    if not program:
        raise RuntimeError("không tìm thấy chương trình claude")
    with tempfile.TemporaryDirectory() as empty:  # so that no project file is read
        got = subprocess.run(command(program), input=text, capture_output=True, text=True, encoding="utf-8",
                             cwd=empty, timeout=TIMEOUT, check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        answer = json.loads(got.stdout)
    except ValueError:
        said = " ".join((got.stderr or got.stdout).split())[:150]
        raise RuntimeError(f"claude trả lời không đọc được (mã {got.returncode}): {said}") from None
    if answer.get("is_error") or "structured_output" not in answer:
        raise RuntimeError(f"claude báo lỗi: {str(answer.get('result') or answer.get('subtype'))[:150]}")
    return answer["structured_output"]["ideas"]


def _line(record):
    d = record["data"]
    m = d["metrics"]
    number = lambda x: "?" if x is None else f"{x:.3f}"  # noqa: E731
    return (f"{json.dumps(d['spec'], separators=(',', ':'))} trades={m['trades']} mean_R={number(m['expectancy'])} "
            f"win={number(m['win_rate'])} p={number(m['p'])}")


def prompt(loop):
    """The blocks, the discovery results so far, and the task. How methods did on confirmation data stays out, or new
    ideas would be shaped by the data that is to judge them."""
    ledger = loop.ledger
    tried = [r for r in ledger.of_kind("trial") if (r["data"].get("metrics") or {}).get("trades", 0) >= 100]
    best = sorted(tried, key=lambda r: r["data"]["metrics"]["p"])[:25]
    worst = sorted(tried, key=lambda r: r["data"]["metrics"]["expectancy"])[:8]
    setups = {n: {"family": b.family, "needs_real_trades": b.needs == "aggressor", "params": b.params}
              for n, b in GRAMMAR.setups.items()}
    filters = {n: {"needs_real_trades": b.needs == "aggressor", "params": b.params} for n, b in GRAMMAR.filters.items()}
    say = lambda x: json.dumps(x, separators=(",", ":"))  # noqa: E731
    return "\n".join([
        "You design systematic trading methods for prop-firm challenges. A method is a combination of fixed blocks.",
        f"Propose exactly {PER_HOUR} NEW methods with the best chance of a real, lasting edge after costs.",
        "Each needs an economic or behavioural reason (write `why` in one or two plain Vietnamese sentences a beginner",
        "understands). Prefer ideas that differ from each other and from what was tried. Do not just tune numbers of a",
        "result that looks lucky. At least one should use an ict, wyckoff or footprint setup.",
        "Every trial raises the bar for all later methods, so be selective.",
        f"\nSETUPS {say(setups)}\nFILTERS (at most {MAX_FILTERS}, each once) {say(filters)}",
        f"STOPS {say(STOPS)}\nTARGETS {say(TARGETS)}\nEXIT {say(EXIT)}\nTIMEFRAMES {say(TIMEFRAMES)}",
        f"SYMBOL GROUPS (use one of these or a part of one; needs_real_trades works on coins only) {say(UNIVERSES)}",
        'FORM {"tf":..,"universe":[..],"setup":{"block":..,<params>},"filters":[{"block":..,<params>}],'
        '"stop":{"kind":..,<params>},"target":{"kind":..,<params>},"exit":{<params>}}',
        f"\n{ledger.trials} methods were tried on discovery data. Lowest p first:", *map(_line, best),
        "\nWorst average result:", *map(_line, worst),
        "\nAverage R per trade by New York time window and kind of symbol, [trades, mean R], over all methods tried:",
        say({k: {s: [n, round(x, 3)] for s, (n, x) in v.items()} for k, v in loop.pipe.memory.by_hour().items()})])


class Ideas:
    """A chore of the loop. The question runs in a thread, so the loop never waits for it."""

    def __init__(self, loop, folder, source=ask):
        self.loop, self.path, self.source = loop, Path(folder) / "ideas.json", source
        self.state = (json.loads(self.path.read_text("utf-8")) if self.path.exists() else {"asked": 0, "log": []})
        self.thread, self.answer = ThreadPoolExecutor(1), None
        for entry in self.state["log"]:
            if entry["accepted"] and entry["id"] not in loop.pipe.known:
                self._offer(entry["spec"])

    def _offer(self, spec):
        try:
            return self.loop.propose(spec), ""
        except SpecError as e:
            return None, str(e)[:200]

    def tick(self, now):
        """Ask when an hour has passed, and take in an answer that has arrived. True when one was taken in."""
        if self.answer is None:
            if now - self.state["asked"] >= EVERY and not self.loop.ideas:
                self.state["asked"] = now
                write_json(self.path, self.state)
                self.answer = self.thread.submit(self.source, prompt(self.loop))
            return False
        if not self.answer.done():
            return False
        answer, self.answer = self.answer, None
        if answer.exception():
            self.loop.problem(f"Claude: {answer.exception()}")
            return True
        accepted = 0
        for given in answer.result()[:20]:
            spec = given.get("spec") if isinstance(given, dict) else None
            id_, reason = (self._offer(spec) if accepted < PER_HOUR
                           else (None, f"vượt giới hạn {PER_HOUR} ý tưởng mỗi giờ"))
            accepted += id_ is not None
            name = describe(GRAMMAR.normal(spec))[0] if id_ else "Ý tưởng không hợp lệ"
            self.state["log"].append({"at": now, "id": id_, "accepted": id_ is not None, "reason": reason, "name": name,
                                      "why": str(given.get("why") if isinstance(given, dict) else "")[:400],
                                      "spec": spec})
        self.state["log"] = self.state["log"][-LOG:]
        write_json(self.path, self.state)
        return True
