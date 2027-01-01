"""Fill data/market. Every step resumes where it stopped: python -m propfinder.data.pull mt5|klines|footprints|daily"""
import datetime as dt
import logging
import sys
import time
from functools import partial
from pathlib import Path

import numpy as np

from ..footprint import FOOTPRINT, build_stream
from ..instruments import INSTRUMENTS
from ..lock import single_instance
from ..workers import attempt, stream
from . import binance, mt5
from .store import Store, load_array, save_array

ROOT = Path("data/market")
log = logging.getLogger(__name__)


DAILY_FROM = dt.date(2026, 12, 1)  # older history comes in whole months


def _periods(today=None):
    """Every month before DAILY_FROM, then every finished day."""
    today = today or dt.datetime.now(dt.UTC).date()
    for month in range(2020 * 12, DAILY_FROM.year * 12 + DAILY_FROM.month - 1):
        yield f"{month // 12}-{month % 12 + 1:02d}"
    day = DAILY_FROM
    while day < today:
        yield day.isoformat()
        day += dt.timedelta(days=1)


def _marker(root, kind, symbol, period):
    return root / "pulled" / kind / f"{symbol}-{period}"


def complete(root, symbol):
    """Whether every month of a coin has been fetched, or is known not to exist."""
    return all(_marker(Path(root), kind, symbol, p).exists()
               for kind in ("klines", "footprints") for p in _periods() if len(p) == 7)


def _mark(path, rows):
    """Remember a finished period. An empty recent one may simply not be published yet, so it is asked again."""
    recent = (dt.datetime.now(dt.UTC) - dt.timedelta(days=75)).strftime("%Y-%m")
    if not rows and path.name.split("-", 1)[1][:7] >= recent:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def pull_mt5(root=ROOT, symbols=None):
    """Bars, contract terms and measured spreads for every symbol the demo account offers."""
    terminal, store = mt5.connect(), Store(root)
    this_year = dt.datetime.now(dt.UTC).year
    for symbol in symbols or [s for s, i in INSTRUMENTS.items() if i.mt5]:
        try:
            mt5.save_spec(root, symbol, mt5.read_spec(terminal, symbol))
            hourly, price = mt5.measure_spread(terminal, symbol)
            (root / "spreads").mkdir(exist_ok=True)
            np.savez(root / "spreads" / f"{symbol}.npz", hourly=hourly, price=price)
            first = 2010 if INSTRUMENTS[symbol].kind in ("forex", "metal") else 2017
            n = attempt(partial(mt5.pull_bars, terminal, store, symbol, first, this_year, hourly, price))
            log.info("%s: %d bars", symbol, n)
        except mt5.TerminalError as e:
            log.error("%s", e)
    terminal.shutdown()


def _footprint_part(root, symbol, period):
    with binance.trades_file(symbol, period) as fh:
        if fh is None:
            return symbol, period, 0
        fp = build_stream(binance.ticks(fh), 300)
    (root / "fp_parts").mkdir(exist_ok=True)
    save_array(root / "fp_parts" / f"{symbol}-{period}.npy", fp)
    return symbol, period, len(fp)


def _footprint_job(job):
    return _footprint_part(*job)


def _each(kind, root, symbols):
    for symbol in symbols or [s for s, i in INSTRUMENTS.items() if i.binance and not i.mt5] + ["ETHUSD", "BTCUSD"]:
        for period in _periods():
            if not _marker(root, kind, symbol, period).exists():
                yield symbol, period


def pull_klines(root=ROOT, symbols=None):
    store = Store(root)
    for symbol, period in _each("klines", root, symbols):
        n = attempt(partial(binance.pull_klines, store, symbol, period))
        _mark(_marker(root, "klines", symbol, period), n)
        log.info("klines %s %s: %d", symbol, period, n)


def pull_footprints(root=ROOT, symbols=None, workers=2):
    """Workers only write their own part file; this process alone merges, so no two writers share a store file."""
    store = Store(root, FOOTPRINT)
    todo = iter([(root, s, p) for s, p in _each("footprints", root, symbols)])
    for (_, symbol, period), got, error in stream(_footprint_job, lambda: next(todo, None), workers):
        if error:  # one bad month must not stop the rest; it is retried on the next run
            log.error("footprint %s %s failed: %s", symbol, period, error)
            continue
        n = got[2]
        if n:
            part = root / "fp_parts" / f"{symbol}-{period}.npy"
            store.write("binance", symbol, "5m", load_array(part))
            part.unlink()
        _mark(_marker(root, "footprints", symbol, period), n)
        log.info("footprint %s %s: %d bars", symbol, period, n)


def pull_daily(root=ROOT, symbols=None):
    """What a new day adds. Contract terms and spreads stay as first measured, so that old results can be repeated."""
    pull_klines(root, symbols)
    pull_footprints(root, symbols, workers=1)
    terminal, store = mt5.connect(), Store(root)
    now = dt.datetime.now(dt.UTC)
    for symbol in symbols or [s for s, i in INSTRUMENTS.items() if i.mt5]:
        measured = np.load(root / "spreads" / f"{symbol}.npz")
        try:
            n = attempt(partial(mt5.pull_bars, terminal, store, symbol, (now - dt.timedelta(days=10)).year, now.year,
                                measured["hourly"], float(measured["price"])))
            log.info("%s: %d bars", symbol, n)
        except mt5.TerminalError as e:
            log.error("%s", e)
    terminal.shutdown()


def alone(root=ROOT):
    """Two downloads at once would overwrite each other's months."""
    return single_instance(Path(root) / "pull.lock")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    started = time.time()
    with alone():
        {"mt5": pull_mt5, "klines": pull_klines, "footprints": pull_footprints, "daily": pull_daily}[sys.argv[1]](
            symbols=sys.argv[2:] or None)
    log.info("finished in %.0f s", time.time() - started)
