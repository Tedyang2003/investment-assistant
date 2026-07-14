from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from app.storage.repositories import FundamentalsSnapshotRepository, PriceBarRepository

# Use of data class to inhibit class ties for SQL Alchemy ORM objects 
@dataclass(frozen=True)
class PriceBarData:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class FundamentalsData:
    as_of: date
    pe_ratio: float | None
    pb_ratio: float | None
    dividend_yield: float | None
    debt_to_equity: float | None
    revenue_growth_yoy: float | None
    earnings_growth_yoy: float | None
    market_cap: float | None



# Facade is built to be able to have infrastructure code for testing
# This allows for entry to actual db but it makes other parts of our code easily swappable for another class
# That gives fake data 
class MarketDataAccess:
    """Read-only facade over the storage layer for signal sources. Signal sources
    depend on this, never on repositories/ORM models directly, so they stay
    testable with plain fixtures and portable if storage internals change."""

    def __init__(self, session: Session):
        self._price_bars = PriceBarRepository(session)
        self._fundamentals = FundamentalsSnapshotRepository(session)

    def get_price_history(self, ticker_symbol: str, limit: int = 365) -> list[PriceBarData]:
        bars = self._price_bars.get_history(ticker_symbol, limit=limit)
        return [
            PriceBarData(date=b.date, open=b.open, high=b.high, low=b.low, close=b.close, volume=b.volume)
            for b in bars
        ]

    def get_latest_fundamentals(self, ticker_symbol: str) -> FundamentalsData | None:
        snapshot = self._fundamentals.get_latest(ticker_symbol)
        if snapshot is None:
            return None
        return FundamentalsData(
            as_of=snapshot.as_of,
            pe_ratio=snapshot.pe_ratio,
            pb_ratio=snapshot.pb_ratio,
            dividend_yield=snapshot.dividend_yield,
            debt_to_equity=snapshot.debt_to_equity,
            revenue_growth_yoy=snapshot.revenue_growth_yoy,
            earnings_growth_yoy=snapshot.earnings_growth_yoy,
            market_cap=snapshot.market_cap,
        )
