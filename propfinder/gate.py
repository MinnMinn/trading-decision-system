"""The bar a method must clear. These numbers are the owner's decision of 2027-01-01; nothing in the loop changes them."""
import math
from typing import NamedTuple

from .splits import PRIOR_RESEARCH

PASS_RATE, FAIL_RATE, HALF_EDGE_RATE = 0.70, 0.10, 0.50
ALPHA_SEALED = 0.05  # chance that luck alone ever earns the label, over all openings together
MIN_TRADES, MIN_SPAN_DAYS = 60, 90
PRIOR_TESTS = sum(p["tests"] for p in PRIOR_RESEARCH)  # earlier research read some of the same prices

# A "steady" setup, the owner's decision of the same day: it earns in every layer and in most years, beyond luck.
GOAL = 5
YEARS_WON, MIN_YEARS, YEAR_TRADES = 0.70, 5, 10  # a year with fewer trades never counts as won


class Verdict(NamedTuple):
    label: str  # ĐẠT | TRƯỢT | CHỜ
    reasons: tuple


def confirm_alpha(trials):
    """Luck allowed at confirmation: 5 % at first, shrinking with every method tried so far."""
    return 0.05 / (1 + (PRIOR_TESTS + trials) / 1000)


def sealed_alpha(opening):
    """Share of ALPHA_SEALED given to the k-th opening ever made; the shares add up to less than the whole."""
    return ALPHA_SEALED * 6 / (math.pi * opening) ** 2


def verdict(m, full, half, alpha):
    """`m` are the sealed metrics, `full` and `half` the challenge with the whole and with half the edge."""
    waiting = []
    if m["trades"] < MIN_TRADES:
        waiting.append(f"mới có {m['trades']} lệnh, cần {MIN_TRADES}")
    if m["span_days"] < MIN_SPAN_DAYS:
        waiting.append(f"mới theo dõi {m['span_days']:.0f} ngày, cần {MIN_SPAN_DAYS}")
    if waiting:
        return Verdict("CHỜ", tuple(waiting))
    failed = []
    if full.passed < PASS_RATE:
        failed.append(f"pass {full.passed:.0%}, cần từ 70%")
    if full.failed >= FAIL_RATE:
        failed.append(f"cháy {full.failed:.0%}, cần dưới 10%")
    if half.passed < HALF_EDGE_RATE:
        failed.append(f"khi lợi thế còn một nửa chỉ pass {half.passed:.0%}, cần từ 50%")
    if m["p"] > alpha:
        failed.append(f"chưa loại trừ được may rủi (p={m['p']:.4f}, cần ≤ {alpha:.4f})")
    return Verdict("TRƯỢT", tuple(failed)) if failed else Verdict("ĐẠT", ())


def years_won(years):
    """(share of years with a profit, number of years with enough trades). A losing year counts however few its trades."""
    full = sum(n >= YEAR_TRADES for _, n, _ in years)
    won = sum(n >= YEAR_TRADES and total > 0 for _, n, total in years)
    lost = sum(total <= 0 for _, _, total in years)
    return (won / (won + lost) if won else 0.0), full


def steady(layers, years, m, alpha):
    """Why a setup does not count as steady; empty when it does. `layers` is the average R per layer, `years` holds
    [year, trades, sum of R] over all layers, `m` the sealed metrics."""
    names = {"discovery": "tìm kiếm", "confirmation": "kiểm tra lại", "sealed": "niêm phong"}
    out = [f"không có lãi trên dữ liệu {names[k]}" for k, mean in layers.items() if not mean > 0]
    share, count = years_won(years)
    if count < MIN_YEARS:
        out.append(f"mới có {count} năm đủ lệnh, cần {MIN_YEARS}")
    elif share < YEARS_WON:
        out.append(f"chỉ có lãi ở {share:.0%} số năm, cần từ {YEARS_WON:.0%}")
    if m["trades"] < MIN_TRADES or m["span_days"] < MIN_SPAN_DAYS:
        out.append("chưa đủ dữ liệu niêm phong")
    if m["p"] > alpha:
        out.append(f"chưa loại trừ được may rủi (p={m['p']:.4f}, cần ≤ {alpha:.4f})")
    return tuple(out)
