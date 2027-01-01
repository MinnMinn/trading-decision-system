"""A trading method is data, never code: tested blocks with values from fixed lists, checked here before any use."""
import hashlib
import json
from collections.abc import Callable
from typing import NamedTuple

from .instruments import INSTRUMENTS, PAIRS
from .splits import split


class SpecError(ValueError):
    """Why a method description was refused."""


class Block(NamedTuple):
    family: str
    run: Callable | None
    params: dict  # name -> allowed values; the first is the default
    needs: str | None = None  # "aggressor": real trades with a known side; "pair": a partner symbol


TIMEFRAMES = ("5m", "15m", "30m", "1h")
STOPS = {"atr": {"mult": (2.0, 1.0, 1.5, 3.0, 4.0)}, "structure": {"pad": (0.1, 0.0, 0.25, 0.5, 1.0)}}
TARGETS = {"rr": {"rr": (2.0, 0.5, 0.75, 1.0, 1.5, 3.0, 4.0, 6.0)}, "structure": {"least": (1.0, 0.5, 1.5)}}
EXIT = {"hold": ("day", "1h", "3h", "2d", "5d"), "breakeven": (0.0, 1.0, 1.5), "trail": (0.0, 1.0, 2.0, 3.0)}
MAX_FILTERS = 3

_FX = tuple(s for s, i in INSTRUMENTS.items() if i.kind == "forex")
_COINS = tuple(s for s, i in INSTRUMENTS.items() if i.kind == "crypto" and not i.mt5)
UNIVERSES = {
    "forex": [_FX, _FX[:7], ("EURUSD", "GBPUSD"), ("USDJPY", "EURJPY", "GBPJPY"), ("AUDUSD", "NZDUSD", "USDCAD"),
              *((s,) for s in _FX)],
    "metal": [("XAUUSD", "XAGUSD"), ("XAUUSD",), ("XAGUSD",)],
    "index": [("US500", "US30", "USTEC"), ("DE40", "EU50", "FRA40", "UK100"), ("US500", "US30", "USTEC", "DE40", "UK100"),
              ("USTEC",), ("US30",), ("US500",), ("DE40",)],
    "coin": [_COINS, ("XRPUSD", "ADAUSD", "DOGEUSD"), ("BNBUSD", "LINKUSD", "LTCUSD"), ("BTCUSD", "ETHUSD"),
             ("BTCUSD",), ("ETHUSD",)],
}
_TOP = ("tf", "universe", "setup", "filters", "stop", "target", "exit")


def _pick(where, given, allowed):
    """Fill defaults and check every value against its list; the listed value is returned, so 2 and 2.0 agree."""
    extra = set(given) - set(allowed)
    if extra:
        raise SpecError(f"{where}: unknown field {sorted(map(str, extra))}")
    out = {}
    for name, values in allowed.items():
        value = given.get(name, values[0])
        if not isinstance(value, (str, int, float, bool)) or value not in values:
            raise SpecError(f"{where}.{name}: {value!r} is not one of {list(values)}")
        out[name] = values[values.index(value)]
    return out


def _kind(where, given, kinds):
    if not isinstance(given, dict) or not isinstance(given.get("kind"), str) or given["kind"] not in kinds:
        raise SpecError(f"{where}: kind must be one of {list(kinds)}")
    rest = {k: v for k, v in given.items() if k != "kind"}
    return {"kind": given["kind"], **_pick(where, rest, kinds[given["kind"]])}


class Grammar:
    def __init__(self, setups, filters):
        self.setups, self.filters = setups, filters

    @property
    def families(self):
        return sorted({b.family for b in self.setups.values()})

    def family(self, spec):
        return self.setups[spec["setup"]["block"]].family

    def _block(self, where, given, blocks):
        if not isinstance(given, dict) or not isinstance(given.get("block"), str) or given["block"] not in blocks:
            name = given.get("block") if isinstance(given, dict) else given
            raise SpecError(f"{where}: no block named {name!r}")
        rest = {k: v for k, v in given.items() if k != "block"}
        return {"block": given["block"], **_pick(where, rest, blocks[given["block"]].params)}

    def normal(self, spec):
        """The one canonical form of a valid description. Raises SpecError with the reason otherwise."""
        if not isinstance(spec, dict):
            raise SpecError("a method must be an object")
        if set(spec) - set(_TOP):
            raise SpecError(f"unknown field {sorted(map(str, set(spec) - set(_TOP)))}")
        if spec.get("tf") not in TIMEFRAMES:
            raise SpecError(f"tf must be one of {list(TIMEFRAMES)}")
        setup = self._block("setup", spec.get("setup"), self.setups)
        given = spec.get("filters", [])
        if not isinstance(given, list) or len(given) > MAX_FILTERS:
            raise SpecError(f"filters must be a list of at most {MAX_FILTERS}")
        filters = sorted((self._block("filter", f, self.filters) for f in given), key=lambda f: f["block"])
        names = [f["block"] for f in filters]
        if len(set(names)) < len(names):
            raise SpecError("the same filter is used twice")
        exits = spec.get("exit", {})
        if not isinstance(exits, dict):
            raise SpecError("exit must be an object")
        return {"tf": spec["tf"], "universe": self._universe(spec.get("universe"), [setup, *filters]), "setup": setup,
                "filters": filters, "stop": _kind("stop", spec.get("stop"), STOPS),
                "target": _kind("target", spec.get("target"), TARGETS), "exit": _pick("exit", exits, EXIT)}

    def _universe(self, symbols, blocks):
        if not isinstance(symbols, list) or not symbols or not all(isinstance(s, str) for s in symbols):
            raise SpecError("universe must be a list of symbols")
        unknown = set(symbols) - set(INSTRUMENTS)
        if unknown:
            raise SpecError(f"unknown symbols {sorted(unknown)}")
        if len({split(s) for s in symbols}) > 1:
            raise SpecError("symbols with different data layers cannot share one method")
        for b in blocks:
            block = self.setups.get(b["block"]) or self.filters[b["block"]]
            if block.needs == "aggressor" and not all(INSTRUMENTS[s].binance for s in symbols):
                raise SpecError(f"{b['block']} needs the real aggressor side, which forex and CFD feeds do not have")
            if block.needs == "pair" and not all(s in PAIRS for s in symbols):
                raise SpecError(f"{b['block']} needs a partner symbol to compare with")
        return sorted(set(symbols))

    def symbols(self, spec):
        """Every symbol whose prices the method reads: its own and the partners it compares them with."""
        blocks = [self.setups[spec["setup"]["block"]], *(self.filters[f["block"]] for f in spec["filters"])]
        pairs = {PAIRS[s][0] for s in spec["universe"]} if any(b.needs == "pair" for b in blocks) else set()
        return sorted({*spec["universe"], *pairs})

    def method_id(self, spec):
        text = json.dumps(self.normal(spec), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode()).hexdigest()[:12]

    # ---- search moves ----
    def sample(self, rng, family, kinds=None):
        """A random method of this family."""
        names = sorted(n for n, b in self.setups.items() if b.family == family)
        name = names[rng.integers(len(names))]
        needs = self.setups[name].needs == "aggressor"
        kinds = ["coin"] if needs else list(kinds or UNIVERSES)
        groups = UNIVERSES[kinds[rng.integers(len(kinds))]]
        universe = list(groups[rng.integers(len(groups))])
        usable = sorted(n for n, b in self.filters.items()
                        if all({"aggressor": INSTRUMENTS[s].binance, "pair": s in PAIRS}.get(b.needs, True)
                               for s in universe))
        count = int(rng.choice([0, 1, 2], p=[0.35, 0.4, 0.25]))
        chosen = rng.choice(usable, size=min(count, len(usable)), replace=False)
        stop, target = (str(rng.choice(list(t))) for t in (STOPS, TARGETS))
        return self.normal({
            "tf": str(rng.choice(TIMEFRAMES)), "universe": universe,
            "setup": {"block": name, **_draw(rng, self.setups[name].params)},
            "filters": [{"block": str(f), **_draw(rng, self.filters[str(f)].params)} for f in chosen],
            "stop": {"kind": stop, **_draw(rng, STOPS[stop])}, "target": {"kind": target, **_draw(rng, TARGETS[target])},
            "exit": _draw(rng, EXIT)})

    def mutate(self, spec, rng):
        """A neighbour: the same setup with one part redrawn."""
        family, before = self.family(spec), self.method_id(spec)
        while True:
            other = self.sample(rng, family)
            part = str(rng.choice(_TOP))
            new = {**spec}
            if part == "setup":
                name = spec["setup"]["block"]
                new["setup"] = {"block": name, **_draw(rng, self.setups[name].params)}
            else:
                new[part] = other[part]
            try:
                new = self.normal(new)
            except SpecError:
                continue
            if self.method_id(new) != before:
                return new


def _draw(rng, params):
    return {k: v[rng.integers(len(v))] for k, v in params.items()}
