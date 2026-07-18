from abc import ABC, abstractmethod
from dataclasses import dataclass


# What the screener returns for one symbol - just enough to filter/rank/display
# candidates. Deliberately doesn't include price history, fundamentals, or a
# precise asset_type: once a candidate is worth pursuing, the discovery job
# fetches that via the existing DataProvider/ingest_symbol, the same as any
# other ticker. Keeping this separate means discovery never depends on ingestion's
# data shape, and a future discovery source doesn't have to fake fields it can't
# provide.
@dataclass(frozen=True)
class DiscoveredTickerCandidate:
    symbol: str
    name: str
    sector: str | None
    market_cap: float | None
    country: str | None


@dataclass(frozen=True)
class DiscoveryCriteria:
    min_market_cap: float | None = None
    exchange: str | None = None  # "nasdaq" | "nyse" | "amex" | None (all)
    max_candidates: int = 50


# Abstract interface every ticker-discovery source must implement (Nasdaq's
# screener now, swappable later without touching the discovery job that calls
# this) - mirrors app.ingestion.provider.DataProvider's role for ingestion.
class DiscoveryProvider(ABC):
    @abstractmethod
    def find_candidates(self, criteria: DiscoveryCriteria) -> list[DiscoveredTickerCandidate]: ...
