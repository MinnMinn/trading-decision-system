"""Fill data/market. Every step resumes where it stopped: python -m propfinder.data.pull mt5|klines|footprints"""
import datetime as dt
import logging
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np

from ..footprint import FOOTPRINT, build_stream
from ..instruments import INSTRUMENTS
from . import binance, mt5
from .store import Store, save_array

ROOT = Path("data/market")
log = logging.getLogger(__name__)


def _months(first=(2020, 1)):
    today = dt.datetime.now(dt.UTC).date()
    y, m = first
    while (y, m) < (today.year, today.month):
        yield f"{y}-{m:02d}"
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)


def _marker(root, kind, symbol, period):
    return root / "pulled" / kind / f"{symbol}-{period}"


def _mark(path, rows):
    """Remember a finished month. An empty recent month may simply not be published yet, so it is asked again."""
    recent = (dt.datetime.now(dt.UTC) - dt.timedelta(days=75)).strftime("%Y-%m")
    if not rows and path.name[-7:] >= recent:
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
            log.info("%s: %d bars", symbol, mt5.pull_bars(terminal, store, symbol, first, this_year, hourly, price))
        except mt5.TerminalError as e:
            log.error("%s", e)
    terminal.shutdown()


def _footprint_month(root, symbol, period):
    body = binance.download("aggTrades", symbol, period)
    if body is None:
        return symbol, period, 0
    fp = build_stream(binance.ticks(body), 300)
    Store(root, FOOTPRINT).folder("binance", symbol, "5m").mkdir(parents=True, exist_ok=True)
    (root / "fp_parts").mkdir(exist_ok=True)
    save_array(root / "fp_parts" / f"{symbol}-{period}.npy", fp)
    return symbol, period, len(fp)


def _each_month(kind, root, symbols):
    for symbol in symbols or [s for s, i in INSTRUMENTS.items() if i.binance and not i.mt5] + ["ETHUSD", "BTCUSD"]:
        for period in _months():
            if not _marker(root, kind, symbol, period).exists():
                yield symbol, period


def pull_klines(root=ROOT, symbols=None):
    store = Store(root)
    for symbol, period in _each_month("klines", root, symbols):
        n = binance.pull_klines(store, symbol, period)
        _mark(_marker(root, "klines", symbol, period), n)
        log.info("klines %s %s: %d", symbol, period, n)


def pull_footprints(root=ROOT, symbols=None, workers=2):
    """Workers only write their own part file; this process alone merges, so no two writers share a store file."""
    from .store import load_array
    store = Store(root, FOOTPRINT)
    with ProcessPoolExecutor(workers) as pool:
        jobs = {pool.submit(_footprint_month, root, s, p): (s, p) for s, p in _each_month("footprints", root, symbols)}
        for job in as_completed(jobs):
            symbol, period = jobs[job]
            try:
                _, _, n = job.result()
            except Exception as e:  # one bad month must not stop the rest; it is retried on the next run
                log.error("footprint %s %s failed: %s", symbol, period, e)
                continue
            if n:
                part = root / "fp_parts" / f"{symbol}-{period}.npy"
                store.write("binance", symbol, "5m", load_array(part))
                part.unlink()
            _mark(_marker(root, "footprints", symbol, period), n)
            log.info("footprint %s %s: %d bars", symbol, period, n)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    started = time.time()
    {"mt5": pull_mt5, "klines": pull_klines, "footprints": pull_footprints}[sys.argv[1]](
        symbols=sys.argv[2:] or None)
    log.info("finished in %.0f s", time.time() - started)
