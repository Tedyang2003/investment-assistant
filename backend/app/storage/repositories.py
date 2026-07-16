from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storage.models import AggregateScore, FundamentalsSnapshot, PriceBar, SignalScore, SignalSourceConfig, Ticker

# Collection of Tickers
class TickerRepository:
    def __init__(self, session: Session):
        self.session = session

    # Upsert pattern. If Row exists update, else insert
    def upsert(self, symbol: str, name: str, asset_type: str, exchange: str | None = None) -> Ticker:
        ticker = self.session.get(Ticker, symbol)

        # If no ticker add one
        if ticker is None:
            ticker = Ticker(symbol=symbol, name=name, asset_type=asset_type, exchange=exchange)
            self.session.add(ticker)
        else:
            ticker.name = name
            ticker.asset_type = asset_type
            ticker.exchange = exchange
            ticker.is_active = True
        self.session.flush()
        return ticker

    # Check existence and get a single row based on symbol
    def get(self, symbol: str) -> Ticker | None:
        return self.session.get(Ticker, symbol)

    # Get all active tickers
    def list_active(self) -> list[Ticker]:
        return list(self.session.scalars(select(Ticker).where(Ticker.is_active.is_(True))))

    # Set ticker to be inactive
    def deactivate_not_in(self, active_symbols: list[str]) -> None:
        """Marks tickers no longer in the tracked universe as inactive, without deleting their history."""
        tickers = self.session.scalars(
            select(Ticker).where(Ticker.is_active.is_(True), Ticker.symbol.not_in(active_symbols))
        )
        for ticker in tickers:
            ticker.is_active = False


# Store price bar data
class PriceBarRepository:
    def __init__(self, session: Session):
        self.session = session

    # Upsert pattern. If Row exists update, else insert
    def upsert(
        self, ticker_symbol: str, bar_date: date, open: float, high: float, low: float, close: float, volume: int
    ) -> PriceBar:
        bar = self.session.scalar(
            select(PriceBar).where(PriceBar.ticker_symbol == ticker_symbol, PriceBar.date == bar_date)
        )

        # If no price bar add the bar
        if bar is None:
            bar = PriceBar(
                ticker_symbol=ticker_symbol, date=bar_date, open=open, high=high, low=low, close=close, volume=volume
            )
            self.session.add(bar)
        else:
            bar.open, bar.high, bar.low, bar.close, bar.volume = open, high, low, close, volume
        self.session.flush()
        return bar

    # Get history for price bar ORDER BY date 
    def get_history(self, ticker_symbol: str, limit: int = 365) -> list[PriceBar]:
        return list(
            self.session.scalars(
                select(PriceBar)
                .where(PriceBar.ticker_symbol == ticker_symbol)
                .order_by(PriceBar.date.desc())
                .limit(limit)
            )
        )


# Snap Shot Repository
class FundamentalsSnapshotRepository:
    def __init__(self, session: Session):
        self.session = session

    # Upsert pattern. If Row exists update, else insert
    def upsert(self, ticker_symbol: str, as_of: date, **fields: float | None) -> FundamentalsSnapshot:
        snapshot = self.session.scalar(
            select(FundamentalsSnapshot).where(
                FundamentalsSnapshot.ticker_symbol == ticker_symbol, FundamentalsSnapshot.as_of == as_of
            )
        )

        # If not snap shot, create one
        if snapshot is None:
            snapshot = FundamentalsSnapshot(ticker_symbol=ticker_symbol, as_of=as_of, **fields)
            self.session.add(snapshot)
        else:
            for key, value in fields.items():
                setattr(snapshot, key, value)
        self.session.flush()
        return snapshot

    # Get the latest snapshot via ORDER BY as_of, LIMIT = 1 
    def get_latest(self, ticker_symbol: str) -> FundamentalsSnapshot | None:
        return self.session.scalar(
            select(FundamentalsSnapshot)
            .where(FundamentalsSnapshot.ticker_symbol == ticker_symbol)
            .order_by(FundamentalsSnapshot.as_of.desc())
            .limit(1)
        )


# Signal Config Repository
class SignalSourceConfigRepository:
    def __init__(self, session: Session):
        self.session = session

    # List all enabled source configs
    def list_enabled(self) -> list[SignalSourceConfig]:
        return list(self.session.scalars(select(SignalSourceConfig).where(SignalSourceConfig.enabled.is_(True))))

    #  Meant for the aggregator to create a persistent entry if he cannot find a setting
    def get_or_create(self, source_id: str, default_weight: float = 1.0) -> SignalSourceConfig:
        """Sources are code-first (registered in the SignalSourceRegistry) — this seeds a
        config row with defaults the first time a source is seen, so the aggregator always
        has an enabled/weight to read even before anyone visits a settings screen."""
        config = self.session.get(SignalSourceConfig, source_id)
        if config is None:
            config = SignalSourceConfig(source_id=source_id, enabled=True, weight=default_weight)
            self.session.add(config)
            self.session.flush()
        return config

    # Enable a source config
    def set_enabled(self, source_id: str, enabled: bool) -> None:
        config = self.session.get(SignalSourceConfig, source_id)
        if config is not None:
            config.enabled = enabled


# Signal Score Repository
class SignalScoreRepository:
    def __init__(self, session: Session):
        self.session = session

    # Upsert pattern. If Row exists update, else insert
    def upsert(
        self,
        ticker_symbol: str,
        source_id: str,
        score: float,
        confidence: float | None,
        rationale: dict,
        stale: bool = False,
    ) -> SignalScore:
        row = self.session.scalar(
            select(SignalScore).where(
                SignalScore.ticker_symbol == ticker_symbol, SignalScore.source_id == source_id
            )
        )

        # If no score for that signal and ticker, create one
        if row is None:
            row = SignalScore(
                ticker_symbol=ticker_symbol,
                source_id=source_id,
                score=score,
                confidence=confidence,
                rationale=rationale,
                stale=stale,
            )
            self.session.add(row)
        else:
            row.score, row.confidence, row.rationale, row.stale = score, confidence, rationale, stale
        self.session.flush()
        return row

    #  Get the scores for a ticker
    def get_for_ticker(self, ticker_symbol: str) -> list[SignalScore]:
        return list(self.session.scalars(select(SignalScore).where(SignalScore.ticker_symbol == ticker_symbol)))

    # Get scores for multiple tickers
    def get_for_tickers(self, ticker_symbols: list[str]) -> list[SignalScore]:
        return list(self.session.scalars(select(SignalScore).where(SignalScore.ticker_symbol.in_(ticker_symbols))))

# Aggregate scores 
class AggregateScoreRepository:
    def __init__(self, session: Session):
        self.session = session

    # Upsert pattern. If Row exists update, else insert
    def upsert(
        self, ticker_symbol: str, aggregate_score: float, source_count: int, disagreement: float | None = None
    ) -> AggregateScore:
        row = self.session.get(AggregateScore, ticker_symbol)

        # If no aggregate score for that ticker, create one
        if row is None:
            row = AggregateScore(
                ticker_symbol=ticker_symbol,
                aggregate_score=aggregate_score,
                source_count=source_count,
                disagreement=disagreement,
            )
            self.session.add(row)
        else:
            row.aggregate_score, row.source_count, row.disagreement = aggregate_score, source_count, disagreement
        self.session.flush()
        return row

    # Get a single ticker's aggregate row, if it's been scored yet
    def get(self, ticker_symbol: str) -> AggregateScore | None:
        return self.session.get(AggregateScore, ticker_symbol)

    # Get a full board ORDER BY highest score
    def list_board(self, limit: int = 100) -> list[AggregateScore]:
        return list(
            self.session.scalars(
                select(AggregateScore).order_by(AggregateScore.aggregate_score.desc()).limit(limit)
            )
        )