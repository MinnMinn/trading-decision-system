"""Every tradable or researched symbol, once. Names differ per provider; the canonical name is the key."""
from typing import NamedTuple


class Instrument(NamedTuple):
    symbol: str
    kind: str  # forex | metal | index | crypto
    currencies: tuple  # whose news moves it
    mt5: str | None = None  # FTMO name; None means research only
    dukascopy: str | None = None
    duka_scale: float = 1e5  # Dukascopy prices are integers in these units
    binance: str | None = None

    @property
    def continuous(self):
        return self.kind == "crypto"


def _fx(pair, scale=1e5):
    return Instrument(pair, "forex", (pair[:3], pair[3:]), pair, pair, scale)


_ALL = [
    _fx("EURUSD"), _fx("GBPUSD"), _fx("USDJPY", 1e3), _fx("USDCHF"), _fx("AUDUSD"), _fx("USDCAD"), _fx("NZDUSD"),
    _fx("EURJPY", 1e3), _fx("GBPJPY", 1e3),
    Instrument("XAUUSD", "metal", ("USD",), "XAUUSD", "XAUUSD", 1e3),
    Instrument("XAGUSD", "metal", ("USD",), "XAGUSD", "XAGUSD", 1e3),
    Instrument("US500", "index", ("USD",), "US500.cash"),
    Instrument("US30", "index", ("USD",), "US30.cash"),
    Instrument("USTEC", "index", ("USD",), "US100.cash"),
    Instrument("US2000", "index", ("USD",), "US2000.cash"),
    Instrument("DE40", "index", ("EUR",), "GER40.cash"),
    Instrument("FRA40", "index", ("EUR",), "FRA40.cash"),
    Instrument("EU50", "index", ("EUR",), "EU50.cash"),
    Instrument("SPN35", "index", ("EUR",), "SPN35.cash"),
    Instrument("N25", "index", ("EUR",), "N25.cash"),
    Instrument("UK100", "index", ("GBP",), "UK100.cash"),
    Instrument("JP225", "index", ("JPY",), "JP225.cash"),
    Instrument("HK50", "index", ("CNY", "HKD"), "HK50.cash"),
    Instrument("AUS200", "index", ("AUD",), "AUS200.cash"),
    Instrument("BTCUSD", "crypto", ("USD",), "BTCUSD", binance="BTCUSDT"),
    Instrument("ETHUSD", "crypto", ("USD",), "ETHUSD", binance="ETHUSDT"),
    *(Instrument(f"{c}USD", "crypto", ("USD",), binance=f"{c}USDT")
      for c in ("XRP", "BNB", "DOGE", "ADA", "LINK", "LTC")),
]
INSTRUMENTS = {i.symbol: i for i in _ALL}

# The only symbols an order may name (owner, 2027-01-01). Research-only symbols have no MT5 name.
EXECUTABLE = frozenset(i.symbol for i in _ALL if i.mt5)

# symbol -> (the one it usually moves with, 1 along or -1 opposite). Both always have the same data layers.
PAIRS = {
    "EURUSD": ("GBPUSD", 1), "GBPUSD": ("EURUSD", 1), "AUDUSD": ("NZDUSD", 1), "NZDUSD": ("AUDUSD", 1),
    "USDCHF": ("EURUSD", -1), "USDCAD": ("AUDUSD", -1), "USDJPY": ("EURJPY", 1), "EURJPY": ("GBPJPY", 1),
    "GBPJPY": ("EURJPY", 1), "XAUUSD": ("XAGUSD", 1), "XAGUSD": ("XAUUSD", 1),
    "US500": ("USTEC", 1), "USTEC": ("US500", 1), "US30": ("US500", 1), "US2000": ("US500", 1),
    "DE40": ("EU50", 1), "EU50": ("DE40", 1), "FRA40": ("EU50", 1), "UK100": ("EU50", 1),
    "BTCUSD": ("ETHUSD", 1), "ETHUSD": ("BTCUSD", 1), "XRPUSD": ("ADAUSD", 1), "ADAUSD": ("XRPUSD", 1),
    "DOGEUSD": ("XRPUSD", 1), "LTCUSD": ("LINKUSD", 1), "LINKUSD": ("LTCUSD", 1), "BNBUSD": ("LTCUSD", 1),
}
