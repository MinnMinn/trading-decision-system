import numpy as np
import pandas as pd
import pytest

from propfinder.funds import PROGRAMS, Days, challenge, play

ONE = 0.01  # risk per trade: 1R is 1 %


def days(*rows):
    """Each row is a day; each item a trade (r, mae) taken one after another, or a list of trades open together."""
    out = []
    for d, row in enumerate(rows):
        t = d * 86400
        for item in row:
            group = item if isinstance(item, list) else [item]
            for r, mae in group:
                out.append((d, t, t + 60, r, mae))
            t += 120
    f = pd.DataFrame(out, columns=["day", "entry_ts", "exit_ts", "r", "mae"])
    return Days.of(f, len(rows))


def result(name, *rows, risk=ONE):
    p = PROGRAMS[name]._replace(targets=PROGRAMS[name].targets[:1])
    return play(p, days(*rows), np.arange(len(rows)), risk, brake=1.0)


WIN = (1.0, 0.0)
IDLE = []


def test_pms_11_fund_rules_target_and_trading_days():
    five = [(5.0, 0)]
    assert result("ftmo_2step", five, five) == ("pass", 4)  # two more days are spent on token trades
    assert result("ftmo_2step", *[[(2.5, 0)]] * 4) == ("pass", 4)
    assert result("ftmo_2step", *[[(2.49, 0)]] * 4)[0] == "open"
    assert result("ftmo_1step", *[[(2.5, 0)]] * 4) == ("pass", 4)


def test_pms_11_fund_rules_daily_loss_boundary():
    lose = lambda total: [(-1.0, 1.0)] * int(total) + ([(-(total % 1), total % 1)] if total % 1 else [])  # noqa: E731
    assert result("ftmo_2step", lose(4.9))[0] == "open"
    assert result("ftmo_2step", lose(5))[0] == "fail"
    assert result("ftmo_1step", lose(2.9))[0] == "open"
    assert result("ftmo_1step", lose(3))[0] == "fail"
    assert result("5ers_high_stakes", lose(3.9))[0] == "open"
    assert result("5ers_high_stakes", lose(4))[0] == "fail"
    assert result("5ers_pro_growth", lose(3))[0] == "fail"
    assert result("5ers_bootcamp", lose(4.9))[0] == "open"  # no daily rule; total is 5 %


def test_pms_11_fund_rules_floating_loss_counts():
    assert result("ftmo_1step", [(1.0, 3.0)])[0] == "fail"  # ended in profit, but was 3 % down on the way
    assert result("ftmo_1step", [[(1.0, 1.5), (1.0, 1.5)]])[0] == "fail"  # two positions down together
    assert result("ftmo_1step", [(1.0, 1.5), (1.0, 1.5)])[0] == "open"  # one after the other


def test_pms_11_fund_rules_hyper_growth_pauses_instead_of_failing():
    bad = [(-1, 1)] * 3 + [(-1, 1)] * 2  # the last two never happen: the day is over at -3 %
    assert result("5ers_hyper_growth", bad)[0] == "open"
    assert result("5ers_hyper_growth", bad, [(13.0, 0)]) == ("pass", 2)
    assert result("5ers_hyper_growth", bad, bad)[0] == "fail"  # -6 % in total


def test_pms_11_fund_rules_total_loss_static_and_trailing():
    down = [(-2, 2)]
    assert result("ftmo_2step", *[down] * 4, [(-1.9, 1.9)])[0] == "open"
    assert result("ftmo_2step", *[down] * 5) == ("fail", 5)
    up = [(4, 0)]
    # Static: 8 % up then 10 % down leaves 98 %. Trailing from the best day's end: 108 % - 10 % is the floor.
    path = [up, up, *[down] * 5]
    assert result("ftmo_2step", *path)[0] == "open"
    assert result("ftmo_1step", *path) == ("fail", 7)
    assert result("ftmo_1step", up, up, *[down] * 4, [(-1.9, 1.9)])[0] == "open"


def test_pms_11_fund_rules_best_day_at_most_half():
    assert result("ftmo_1step", [(9, 0)], [(1, 0)])[0] == "open"
    assert result("ftmo_1step", [(5, 0)], [(5, 0)])[0] == "pass"
    assert result("ftmo_1step", [(5.1, 0)], [(5, 0)])[0] == "open"
    assert result("ftmo_1step", [(5.1, 0)], [(5, 0)], [(0.1, 0)])[0] == "pass"


def test_pms_11_fund_rules_profitable_days():
    assert result("5ers_high_stakes", [(5, 0)], [(5, 0)])[0] == "open"
    assert result("5ers_high_stakes", [(5, 0)], [(5, 0)], [(0.49, 0)])[0] == "open"
    assert result("5ers_high_stakes", [(5, 0)], [(5, 0)], [(0.5, 0)]) == ("pass", 3)
    assert result("5ers_pro_growth", [(5, 0)], [(5, 0)], [(0.5, 0)]) == ("pass", 3)


def test_pms_11_fund_rules_phases_start_afresh():
    boot = PROGRAMS["5ers_bootcamp"]
    six = [[(6, 0)]]
    assert play(boot, days(*six * 2), np.arange(2), ONE, 1.0)[0] == "open"
    assert play(boot, days(*six * 3), np.arange(3), ONE, 1.0) == ("pass", 3)
    # After phase one the 5 % floor is measured from the new start again.
    assert play(boot, days(*six, [(-4.9, 4.9)]), np.arange(2), ONE, 1.0)[0] == "open"
    assert play(boot, days(*six, [(-5, 5)]), np.arange(2), ONE, 1.0)[0] == "fail"


def test_own_daily_brake_and_open_risk_cap():
    p = PROGRAMS["ftmo_1step"]
    run = [(-1, 1)] * 5
    assert play(p, days(run), np.arange(1), ONE, brake=0.025)[0] == "fail"  # the third loss lands exactly on 3 %
    assert play(p, days([(-1.3, 1.3)] * 5), np.arange(1), ONE, brake=0.025)[0] == "open"  # stopped at 2.6 %
    # Three positions at once at 1 % would be 3 % open; the third is not taken.
    assert play(p, days([[(-1, 1)] * 3]), np.arange(1), ONE, brake=1.0)[0] == "open"


def test_challenge_separates_a_good_from_a_losing_method():
    rng = np.random.default_rng(0)

    def f(mean):
        n = 1500
        r = rng.normal(mean, 1, n).clip(-1, 4)
        return pd.DataFrame({"entry_ts": np.sort(rng.integers(0, 700, n)) * 86400 + 1_700_000_000, "r": r,
                             "mae": np.clip(-r, 0.3, 1)}).assign(exit_ts=lambda d: d.entry_ts + 600)
    strong = f(0.25)
    good = challenge(strong, PROGRAMS["ftmo_2step"], 0.005, seed=1)
    bad = challenge(f(-0.1), PROGRAMS["ftmo_2step"], 0.005, seed=1)
    assert good.passed > 0.8 and good.failed < 0.1 and 5 < good.median_days < 200
    assert bad.passed < 0.2
    assert good == challenge(strong, PROGRAMS["ftmo_2step"], 0.005, seed=1)


@pytest.mark.parametrize("name", PROGRAMS)
def test_every_program_is_complete(name):
    p = PROGRAMS[name]
    assert p.title and p.targets and 0 < p.total <= 0.1
