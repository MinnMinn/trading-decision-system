"""Stops a method whose live results fall below what was written down before it went live."""
import numpy as np

MIN_LIVE = 20  # trades before any judgement
_LEVEL = 0.002  # per look; the looks of a method's first 200 trades together stay below ~5 %
_SIZES = (20, 30, 50, 75, 100, 150, 200, 300, 500)


def expectation(trades, seed):
    """What the method promises: its average and how bad an unlucky stretch may look, by number of trades."""
    r = trades.r.to_numpy(dtype=float)
    rng = np.random.default_rng(seed)
    floor = {str(n): float(np.quantile(rng.choice(r, (20_000, n)).mean(1), _LEVEL)) for n in _SIZES}
    return {"mean": float(r.mean()), "floor": floor}


def judge(live, expected):
    """Why to stop, or None. `live` holds the closed trades in order."""
    n = len(live)
    if n < MIN_LIVE:
        return None
    size = max(s for s in _SIZES if s <= n)
    mean, floor = float(live.r.iloc[-size:].mean()), expected["floor"][str(size)]
    if mean < floor:
        return (f"{size} lệnh gần nhất trung bình {mean:+.2f}R, tệ hơn mức xấu nhất đã ghi trước ({floor:+.2f}R; "
                f"kỳ vọng {expected['mean']:+.2f}R)")
    return None
