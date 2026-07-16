from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.storage.database import Base

# Ticker table. Main Anchor Point
class Ticker(Base):
    __tablename__ = "tickers"

    symbol: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    asset_type: Mapped[str] = mapped_column(String)  # "stock" | "etf"
    exchange: Mapped[str | None] = mapped_column(String, nullable=True)

    # Is Active Flag. True by default. to prevent deletion of data.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

# Price Bar table. Daily Price Data
class PriceBar(Base):
    __tablename__ = "price_bars"
    
    # Unique Constraint on Ticker Symbol and Date
    __table_args__ = (UniqueConstraint("ticker_symbol", "date", name="uq_price_bar_ticker_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"))
    date: Mapped[date] = mapped_column(Date)
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume: Mapped[int] = mapped_column(Integer)

# Fundamentals Snapshot table. Fundamentals Data
class FundamentalsSnapshot(Base):
    __tablename__ = "fundamentals_snapshots"
    
    # Unique Constraint on Ticker Symbol and As Of Date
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

# Signal Source Config table. Configuration for each strategy.
class SignalSourceConfig(Base):
    __tablename__ = "signal_source_configs"

    # Source ID represents strategy that has its own rules and logic.
    # e.g. "persona.value, persona.growth, persona.momentum, persona.contrarian"
    source_id: Mapped[str] = mapped_column(String, primary_key=True) 
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

# Signal Score table. Scores for each strategy for each ticker.
class SignalScore(Base):
    __tablename__ = "signal_scores"
    __table_args__ = (UniqueConstraint("ticker_symbol", "source_id", name="uq_signal_score_ticker_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticker_symbol: Mapped[str] = mapped_column(ForeignKey("tickers.symbol"))

    # Source ID represents strategy
    source_id: Mapped[str] = mapped_column(String)  # matches SignalSourceMetadata.source_id, no FK

    # Number from -1.0 to +1.0 representing how bullish or bearish that one lens is on that ticker:
    score: Mapped[float] = mapped_column(Float)

    # Number from (0 to 1) — separate from the score itself, this says how sure that source is, given the data it had.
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
