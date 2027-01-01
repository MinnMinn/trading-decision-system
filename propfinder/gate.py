"""The bar a method must clear. These numbers are the owner's decision of 2027-01-01; nothing in the loop changes them."""
import math
from typing import NamedTuple

from .splits import PRIOR_RESEARCH

PASS_RATE, FAIL_RATE, HALF_EDGE_RATE = 0.70, 0.10, 0.50
ALPHA_SEALED = 0.05  # chance that luck alone ever earns the label, over all openings together
MIN_TRADES, MIN_SPAN_DAYS = 60, 90
PRIOR_TESTS = sum(p["tests"] for p in PRIOR_RESEARCH)  # earlier research read some of the same prices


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
