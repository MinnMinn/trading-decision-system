"""Small artificial markets for testing the whole search."""
import numpy as np
import pandas as pd

from propfinder.costs import Costs
from propfinder.market import Market, Series
from propfinder.splits import Split

START = 1_514_930_400  # 2018-01-02T22:00Z
DAY = 288


class World(Market):
    """`days` of prices per layer. `edge` is the drift per bar after 10:00 New York, along the morning's move."""

    def __init__(self, seed, days=(260, 200, 200), edge=0.0, symbols=("EURUSD", "GBPUSD"), noise=3e-4):
        super().__init__()
        self.seed, self.days, self.edge, self.names, self.noise = seed, days, edge, symbols, noise
        cut = START + 86400 * np.cumsum(days)
        self.layers = Split((0, int(cut[0])), (int(cut[0]), int(cut[1])), (int(cut[1]), None))
        self.now = int(cut[2])

    def split(self, symbol):
        return self.layers

    def _load(self, symbol):
        rng = np.random.default_rng([self.seed, self.names.index(symbol)])
        n = DAY * sum(self.days)
        # Normal moves whose size changes from hour to hour, so that bars cluster like real ones but have no memory.
        size = self.noise * np.repeat(np.exp(rng.normal(0, 0.4, n // 12)), 12)
        ret = rng.normal(0, 1, n) * size
        if self.edge:
            shape = ret.reshape(-1, DAY)
            at = 17 * 12  # 17 hours after the 17:00 New York start of the day: 10:00
            lean = np.sign(shape[:, at - 48:at].sum(1))
            shape[:, at:at + 48] += self.edge * lean[:, None]
        x = np.cumsum(ret)
        before = x - ret
        # Exact extremes of a continuous path between open and close (Brownian bridge). Wicks glued on at random would
        # hand resting orders a profit that no real price offers.
        reach = np.sqrt(ret**2 - 2 * size**2 * np.log(rng.random((2, n))))
        high, low = (before + x + reach[0]) / 2, (before + x - reach[1]) / 2
        # Broker days are 24 h in New York time; the year's two clock changes are ignored by using winter stamps only.
        day0 = np.arange(sum(self.days)) * 86400 + START
        ts = (day0[:, None] + 300 * np.arange(DAY)).ravel()
        vol = rng.exponential(100, n)
        bars = pd.DataFrame({"ts": ts, "open": np.exp(before), "high": np.exp(high), "low": np.exp(low),
                             "close": np.exp(x), "volume": vol, "spread": 0.0,
                             "buy": vol / 2, "sell": vol / 2})
        return Series(bars, None, Costs(0.0, 0.0, 0.0, 0.0, 2))
