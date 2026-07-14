from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date


# Plain data returned by any provider - kept separate from ORM models so
# ingestion code never depends on SQLAlchemy, and swapping providers later
# never touches storage.
@dataclass(frozen=True)
class ProviderPriceBar:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class ProviderFundamentals:
    as_of: date
    pe_ratio: float | None
    pb_ratio: float | None
    dividend_yield: float | None
    debt_to_equity: float | None
    revenue_growth_yoy: float | None
    earnings_growth_yoy: float | None
    market_cap: float | None


@dataclass(frozen=True)
class ProviderTickerMetadata:
    name: str
    asset_type: str  # "stock" | "etf"
    exchange: str | None


# Abstract interface every market data source must implement (yfinance now,
# swappable later without touching the ingestion job that calls this).
# Meant for decoupling ingestion logic from data source
# other data sources inherit this for standardised formatting
class DataProvider(ABC):
    @abstractmethod
    def get_ticker_metadata(self, ticker_symbol: str) -> ProviderTickerMetadata | None: ...

    @abstractmethod
    def get_price_history(self, ticker_symbol: str, lookback_days: int = 365) -> list[ProviderPriceBar]: ...

    @abstractmethod
    def get_fundamentals(self, ticker_symbol: str) -> ProviderFundamentals | None: ...
