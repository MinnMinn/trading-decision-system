from math import comb, erfc

import numpy as np
import pandas as pd
import pytest

from propfinder.funds import Chance
from propfinder.gate import ALPHA_SEALED, MIN_SPAN_DAYS, MIN_TRADES, confirm_alpha, sealed_alpha, verdict
from propfinder.stats import edge_p, metrics, t_tail

T0 = 1_704_412_800


def sample(mean=0.3, n=400, days=500, seed=0):
    rng = np.random.default_rng(seed)
    r = np.where(rng.random(n) < (1 + mean) / 3, 2.0, -1.0)
    entry = T0 + np.sort(rng.integers(0, days, n)) * 86400 + 36000
    return pd.DataFrame({"entry_ts": entry, "exit_ts": entry + 3600, "r": r, "mae": np.where(r > 0, 0.4, 1.0)})


def test_pms_13_metrics():
    t = pd.DataFrame({"entry_ts": T0 + 86400 * np.arange(4), "exit_ts": T0 + 86400 * np.arange(4) + 60,
                      "r": [2.0, -1.0, -1.0, 2.0], "mae": [0, 1, 1, 0]})
    m = metrics(t, seed=1)
    assert (m["trades"], m["win_rate"], m["rr"], m["expectancy"]) == (4, 0.5, 2.0, 0.5)
    assert m["max_drawdown_r"] == 2.0
    assert m["profit_factor"] == 2.0
    assert m["low"] <= m["expectancy"] <= m["high"]
    assert {"per_week", "sharpe", "p"} <= set(m)


def test_pms_13_metrics_interval_covers_the_truth():
    hits = sum(m["low"] <= 0.2 <= m["high"] for m in (metrics(sample(0.2, seed=s), seed=s) for s in range(200)))
    assert hits >= 184  # a 95 % interval


def test_pms_13_metrics_of_nothing():
    assert metrics(sample().iloc[:0], seed=1)["trades"] == 0


def test_edge_p_is_uniform_enough_without_an_edge():
    p = np.array([edge_p(sample(0.0, seed=s)) for s in range(600)])
    assert 0.02 <= (p < 0.05).mean() <= 0.08
    assert edge_p(sample(0.5)) < 1e-4


@pytest.mark.parametrize("t, df, p", [  # printed tables of Student's distribution
    (2.262157, 9, 0.025), (3.249836, 9, 0.005), (4.296806, 9, 0.001), (2.462021, 29, 0.01), (1.644854, 10**7, 0.05),
    (0.0, 5, 0.5), (1.0, 1, 0.25), (-2.262157, 9, 0.975)])
def test_t_tail_matches_the_printed_tables(t, df, p):
    assert t_tail(t, df) == pytest.approx(p, rel=1e-4)


@pytest.mark.parametrize("rr", [0.2, 0.5, 1.0, 4.0])
@pytest.mark.parametrize("days", [20, 60, 150])
@pytest.mark.parametrize("allowed", [0.02, 0.0076])  # the bar of discovery, and of the second sealed opening
def test_pms_43_edge_p_is_honest_about_few_days_and_small_targets(rr, days, allowed):
    """A fair game, one trade a day, every possible number of wins with its exact probability: luck may not pass
    more often than allowed. Many small wins and a rare big loss look better than they are."""
    win, real = 1 / (1 + rr), 0.0
    t = pd.DataFrame({"entry_ts": T0 + 86400 * np.arange(days)})
    for k in range(1, days):
        if edge_p(t.assign(r=np.where(np.arange(days) < k, rr, -1.0))) <= allowed:
            real += comb(days, k) * win**k * (1 - win) ** (days - k)
    assert real <= 1.15 * allowed


def test_edge_p_is_honest_when_the_trades_of_a_day_win_and_lose_together():
    rng = np.random.default_rng(3)
    day = np.repeat(np.arange(40), 4)
    t = pd.DataFrame({"entry_ts": T0 + 86400 * day})
    p = np.array([edge_p(t.assign(r=np.where(rng.random(40) < 1 / 1.3, 0.3, -1.0)[day])) for _ in range(4000)])
    assert (p <= 0.02).mean() <= 1.3 * 0.02


def test_edge_p_is_never_easier_than_the_plain_normal_tail():
    """Small wins and one huge loss: the correction must not turn round far out in the tail."""
    for days, loss in ((1000, 100.0), (3000, 218.0)):
        r = np.full(days, 1.0)
        r[0] = -loss
        se = r.std(ddof=1) / days**0.5
        assert edge_p(pd.DataFrame({"entry_ts": T0 + 86400 * np.arange(days), "r": r})) >= erfc(r.mean() / se / 2**0.5) / 2


def test_pms_12_pass_gate_bar_rises_with_every_trial():
    steps = [confirm_alpha(n) for n in (1, 100, 1000, 10_000, 100_000)]
    assert steps == sorted(steps, reverse=True) and steps[0] <= 0.05 and steps[-1] < 0.001
    spent = [sealed_alpha(k) for k in range(1, 5000)]
    assert spent == sorted(spent, reverse=True)
    assert sum(spent) <= ALPHA_SEALED == 0.05


GOOD = {"trades": MIN_TRADES, "span_days": MIN_SPAN_DAYS, "p": 0.001}
FULL, HALF = Chance(0.70, 0.099, 40), Chance(0.50, 0.3, 80)


def test_pms_12_pass_gate_all_three_thresholds_exactly():
    assert verdict(GOOD, FULL, HALF, alpha=0.01).label == "ĐẠT"


@pytest.mark.parametrize("m, full, half, label, why", [
    (GOOD, FULL._replace(passed=0.699), HALF, "TRƯỢT", "70%"),
    (GOOD, FULL._replace(failed=0.10), HALF, "TRƯỢT", "10%"),
    (GOOD, FULL, HALF._replace(passed=0.499), "TRƯỢT", "một nửa"),
    ({**GOOD, "p": 0.011}, FULL, HALF, "TRƯỢT", "may rủi"),
    ({**GOOD, "trades": MIN_TRADES - 1}, FULL, HALF, "CHỜ", "lệnh"),
    ({**GOOD, "span_days": MIN_SPAN_DAYS - 1}, FULL, HALF, "CHỜ", "ngày"),
])
def test_pms_12_pass_gate_missing_one_is_not_a_pass(m, full, half, label, why):
    v = verdict(m, full, half, alpha=0.01)
    assert v.label == label
    assert any(why in r for r in v.reasons)


def test_earlier_research_counts_as_trials():
    from propfinder.splits import PRIOR_RESEARCH
    assert confirm_alpha(0) == pytest.approx(0.05 / (1 + sum(p["tests"] for p in PRIOR_RESEARCH) / 1000))
