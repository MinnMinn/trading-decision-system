import json

import numpy as np
import pytest

from propfinder.grammar import Block, Grammar, SpecError

SETUPS = {
    "gap": Block("ict", None, {"size": (0.5, 1.0), "mid": (False, True)}),
    "climb": Block("trend", None, {"n": (20, 50)}),
    "absorb": Block("footprint", None, {"k": (2, 3)}, needs="aggressor"),
}
FILTERS = {"trend": Block("filter", None, {"n": (50, 200)}), "hours": Block("filter", None, {"name": ("london", "ny")})}
G = Grammar(SETUPS, FILTERS)


def spec(**change):
    base = {"tf": "15m", "universe": ["EURUSD", "GBPUSD"], "setup": {"block": "gap", "size": 1.0, "mid": False},
            "filters": [{"block": "trend", "n": 50}, {"block": "hours", "name": "ny"}],
            "stop": {"kind": "atr", "mult": 2.0}, "target": {"kind": "rr", "rr": 2.0},
            "exit": {"hold": "day", "breakeven": 0.0, "trail": 0.0}}
    return {**base, **change}


@pytest.mark.parametrize("change, reason", [
    ({"tf": "7m"}, "tf"),
    ({"setup": {"block": "magic"}}, "magic"),
    ({"setup": {"block": "gap", "size": 0.77}}, "size"),
    ({"setup": {"block": "gap", "size": 1.0, "code": "import os"}}, "code"),
    ({"filters": [{"block": "trend", "n": 50}] * 2}, "twice"),
    ({"universe": ["EURUSD", "TSLA"]}, "TSLA"),
    ({"universe": ["EURUSD", "XAUUSD"]}, "layer"),
    ({"universe": []}, "universe"),
    ({"stop": {"kind": "none"}}, "stop"),
    ({"target": {"kind": "rr", "rr": 99}}, "rr"),
    ({"setup": {"block": "absorb", "k": 2}}, "aggressor"),
    ({"risk": 5}, "risk"),
    ({"exit": {"hold": "forever"}}, "hold"),
])
def test_pms_17_ideas_bad_spec_is_rejected_with_the_reason(change, reason):
    with pytest.raises(SpecError, match=reason):
        G.normal(spec(**change))


@pytest.mark.parametrize("junk", [None, [], "x", {"setup": 3}, {"tf": {}}, {"filters": "trend"}])
def test_pms_17_ideas_junk_is_rejected_not_crashed_on(junk):
    with pytest.raises(SpecError):
        G.normal({**spec(), **junk} if isinstance(junk, dict) else junk)


def test_pms_17_ideas_equivalent_specs_share_one_id():
    a = spec()
    b = json.loads(json.dumps(spec(
        universe=["GBPUSD", "EURUSD", "EURUSD"], filters=list(reversed(a["filters"])),
        setup={"mid": 0, "size": 1, "block": "gap"}, target={"rr": 2, "kind": "rr"}, exit={"hold": "day"})))
    assert G.method_id(a) == G.method_id(b)
    assert G.method_id(a) != G.method_id(spec(tf="5m"))


def test_random_and_mutated_specs_are_always_valid():
    rng = np.random.default_rng(1)
    seen = set()
    for _ in range(300):
        s = G.sample(rng, family=str(rng.choice(["ict", "trend", "footprint"])))
        m = G.mutate(s, rng)
        assert G.normal(s) == s and G.normal(m) == m
        assert G.method_id(m) != G.method_id(s)
        assert G.family(m) == G.family(s)
        seen.add(G.method_id(s))
    assert len(seen) > 250
