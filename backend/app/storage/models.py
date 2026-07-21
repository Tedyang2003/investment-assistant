from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.storage.database import Base

class Ticker(Base):
    __tablename__ = "tickers"

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    asset_type: Mapped[str] = mapped_column(String)  # "stock" | "etf"
    exchange: Mapped[str | None] = mapped_column(String, nullable=True)

    # "configured" (seeded once from settings.ticker_universe) | "discovered" (found
    # by the discovery job). Informational - records how a ticker entered the system.
    # is_active, not origin, is what decides whether it's part of the tracked universe.
    origin: Mapped[str] = mapped_column(String, default="configured")

    # Whether this ticker is part of the tracked universe. The single source of truth
    # for "should ingestion refresh this" and "should it show on the board" - flipped
    # explicitly via TickerRepository.promote()/untrack(), never as a config side effect.
    # not deleted, so its historical price/score data is preserved. Also doubles
    # as "not yet promoted" for origin="discovered" candidates.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())


class PriceBar(Base):
    __tablename__ = "price_bars"

    __table_args__ = (UniqueConstraint("ticker_symbol", "date", name="uq_price_bar_ticker_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"))
    date: Mapped[date] = mapped_column(Date)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(Integer)


class FundamentalsSnapshot(Base):
    __tablename__ = "fundamentals_snapshots"

    __table_args__ = (UniqueConstraint("ticker_symbol", "as_of", name="uq_fundamentals_ticker_as_of"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"))
    as_of: Mapped[date] = mapped_column(Date)
    pe_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    pb_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    dividend_yield: Mapped[float | None] = mapped_column(Float, nullable=True)
    debt_to_equity: Mapped[float | None] = mapped_column(Float, nullable=True)
    revenue_growth_yoy: Mapped[float | None] = mapped_column(Float, nullable=True)
    earnings_growth_yoy: Mapped[float | None] = mapped_column(Float, nullable=True)
    market_cap: Mapped[float | None] = mapped_column(Float, nullable=True)


class SignalSourceConfig(Base):
    __tablename__ = "signal_source_configs"

    # e.g. "persona.value", "persona.growth", "persona.momentum", "persona.contrarian"
    source_id: Mapped[str] = mapped_column(String, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SignalScore(Base):
    __tablename__ = "signal_scores"
    __table_args__ = (UniqueConstraint("ticker_symbol", "source_id", name="uq_signal_score_ticker_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"))
    source_id: Mapped[str] = mapped_column(String)  # matches SignalSourceMetadata.source_id, no FK

    # Number from -1.0 to +1.0 representing how bullish or bearish that one lens is on that ticker:
    score: Mapped[float] = mapped_column(Float)

    # Number from 0 to 1 - separate from the score itself, this says how sure that source is, given the data it had.
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Rationale "show your work" field: a dict like {"pe_ratio": 15.2, "pe_vs_sector_avg": -0.3}
    rationale: Mapped[dict] = mapped_column(JSON, default=dict)
    computed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    stale: Mapped[bool] = mapped_column(Boolean, default=False)


# Final Aggregate scoring for each ticker based on all signals
class AggregateScore(Base):
    __tablename__ = "aggregate_scores"

    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"), primary_key=True)

    # the single combined number per ticker that the board sorts by.
    aggregate_score: Mapped[float] = mapped_column(Float)

    # Number of sources that contributed to the aggregate score.
    source_count: Mapped[int] = mapped_column(Integer)

    # max(score) - min(score) across contributing sources. Null when source_count < 2
    # (disagreement requires at least two opinions to disagree). See Scoring Model.md
    # "Design choice: spread, not conditional gating" for why this exists.
    disagreement: Mapped[float | None] = mapped_column(Float, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
