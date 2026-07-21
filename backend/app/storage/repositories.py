from datetime import date
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.storage.models import AggregateScore, FundamentalsSnapshot, PriceBar, SignalScore, SignalSourceConfig, Ticker

class TickerRepository:
    def __init__(self, session: Session):
        self.session = session

    def upsert(
        self,
        symbol: str,
        name: str,
        asset_type: str,
        exchange: str | None = None,
        origin: str = "configured",
        is_active: bool = True,
    ) -> Ticker:
        ticker = self.session.get(Ticker, symbol)

        if ticker is None:
            ticker = Ticker(
                symbol=symbol, name=name, asset_type=asset_type, exchange=exchange, origin=origin, is_active=is_active
            )
            self.session.add(ticker)
        else:
            # origin is set once at creation and never overwritten by later upserts.
            ticker.name = name
            ticker.asset_type = asset_type
            ticker.exchange = exchange
            ticker.is_active = is_active

            # Set ticker latest update to now
            ticker.updated_at = func.now()
        self.session.flush()
        return ticker

    def get(self, symbol: str) -> Ticker | None:
        return self.session.get(Ticker, symbol)

    def list_active(self) -> list[Ticker]:
        return list(self.session.scalars(select(Ticker).where(Ticker.is_active.is_(True))))

    def list_known_symbols(self) -> set[str]:
        """Every symbol that's ever been seen, active or not - used to tell whether a
        configured seed symbol is brand new or already tracked/decided-on in the DB."""
        return set(self.session.scalars(select(Ticker.symbol)))

    def list_discovered_candidates(self) -> list[Ticker]:
        """Discovered tickers awaiting a promote/ignore decision - not yet part of the tracked universe."""
        return list(
            self.session.scalars(
                select(Ticker).where(Ticker.origin == "discovered", Ticker.is_active.is_(False))
            )
        )
    
    def list_stale_discovered_candidates(self, limit: int) -> list[Ticker]:
        """Pre Discovered-but-unpromoted candidates ordered oldest-refreshed-first, so a
        refresh job that runs repeatedly makes progress through the whole pool instead
        of getting stuck re-refreshing the same few every time."""
        return list(
            self.session.scalars(
                select(Ticker)
                .where(Ticker.origin == "discovered", Ticker.is_active.is_(False))
                .order_by(Ticker.updated_at.asc())
                .limit(limit)
            )
        )



    def promote(self, symbol: str) -> Ticker | None:
        """Marks a discovered candidate as part of the tracked universe, so future ingestion picks it up."""
        ticker = self.session.get(Ticker, symbol)
        if ticker is not None:
            ticker.is_active = True
        return ticker

    def untrack(self, symbol: str) -> Ticker | None:
        """Removes a ticker from the tracked universe without deleting its history - the
        explicit counterpart to promote(). is_active is the only thing that decides
        whether a ticker is tracked; nothing deactivates it as a side effect anymore."""
        ticker = self.session.get(Ticker, symbol)
        if ticker is not None:
            ticker.is_active = False
        return ticker


class PriceBarRepository:
    def __init__(self, session: Session):
        self.session = session

    def upsert(
        self, ticker_symbol: str, bar_date: date, open: float, high: float, low: float, close: float, volume: int
    ) -> PriceBar:
        bar = self.session.scalar(
            select(PriceBar).where(PriceBar.ticker_symbol == ticker_symbol, PriceBar.date == bar_date)
        )

        if bar is None:
            bar = PriceBar(
                ticker_symbol=ticker_symbol, date=bar_date, open=open, high=high, low=low, close=close, volume=volume
            )
            self.session.add(bar)
        else:
            bar.open, bar.high, bar.low, bar.close, bar.volume = open, high, low, close, volume
        self.session.flush()
        return bar

    def get_history(self, ticker_symbol: str, limit: int = 365) -> list[PriceBar]:
        return list(
            self.session.scalars(
                select(PriceBar)
                .where(PriceBar.ticker_symbol == ticker_symbol)
                .order_by(PriceBar.date.desc())
                .limit(limit)
            )
        )

    def get_latest_for_tickers(self, ticker_symbols: list[str]) -> dict[str, PriceBar]:
        """One query for every symbol's most recent price bar, instead of one query
        per symbol - same N+1-avoidance pattern as FundamentalsSnapshotRepository.
        get_latest_for_tickers. Ordering by (ticker_symbol, date desc) means the
        first row seen per symbol is already the latest one."""
        rows = self.session.scalars(
            select(PriceBar)
            .where(PriceBar.ticker_symbol.in_(ticker_symbols))
            .order_by(PriceBar.ticker_symbol, PriceBar.date.desc())
        )
        latest_by_symbol: dict[str, PriceBar] = {}
        for row in rows:
            latest_by_symbol.setdefault(row.ticker_symbol, row)
        return latest_by_symbol


class FundamentalsSnapshotRepository:
    def __init__(self, session: Session):
        self.session = session

    def upsert(self, ticker_symbol: str, as_of: date, **fields: float | None) -> FundamentalsSnapshot:
        snapshot = self.session.scalar(
            select(FundamentalsSnapshot).where(
                FundamentalsSnapshot.ticker_symbol == ticker_symbol, FundamentalsSnapshot.as_of == as_of
            )
        )

        if snapshot is None:
            snapshot = FundamentalsSnapshot(ticker_symbol=ticker_symbol, as_of=as_of, **fields)
            self.session.add(snapshot)
        else:
            for key, value in fields.items():
                setattr(snapshot, key, value)
        self.session.flush()
        return snapshot

    def get_latest(self, ticker_symbol: str) -> FundamentalsSnapshot | None:
        return self.session.scalar(
            select(FundamentalsSnapshot)
            .where(FundamentalsSnapshot.ticker_symbol == ticker_symbol)
            .order_by(FundamentalsSnapshot.as_of.desc())
            .limit(1)
        )

    def get_latest_for_tickers(self, ticker_symbols: list[str]) -> dict[str, FundamentalsSnapshot]:
        """One query for every symbol's latest snapshot, instead of one query per
        symbol - avoids N+1 when listing a whole page of candidates. Ordering by
        (ticker_symbol, as_of desc) means the first row seen per symbol is already
        the latest one, so keeping just the first occurrence per symbol does the
        "pick latest" work without a second pass or a subquery."""
        rows = self.session.scalars(
            select(FundamentalsSnapshot)
            .where(FundamentalsSnapshot.ticker_symbol.in_(ticker_symbols))
            .order_by(FundamentalsSnapshot.ticker_symbol, FundamentalsSnapshot.as_of.desc())
        )
        latest_by_symbol: dict[str, FundamentalsSnapshot] = {}
        for row in rows:
            latest_by_symbol.setdefault(row.ticker_symbol, row)
        return latest_by_symbol


class SignalSourceConfigRepository:
    def __init__(self, session: Session):
        self.session = session

    def list_enabled(self) -> list[SignalSourceConfig]:
        return list(self.session.scalars(select(SignalSourceConfig).where(SignalSourceConfig.enabled.is_(True))))

    def get_or_create(self, source_id: str, default_weight: float = 1.0) -> SignalSourceConfig:
        """Sources are code-first (registered in the SignalSourceRegistry) - this seeds a
        config row with defaults the first time a source is seen, so the aggregator always
        has an enabled/weight to read even before anyone visits a settings screen."""
        config = self.session.get(SignalSourceConfig, source_id)
        if config is None:
            config = SignalSourceConfig(source_id=source_id, enabled=True, weight=default_weight)
            self.session.add(config)
            self.session.flush()
        return config

    def set_enabled(self, source_id: str, enabled: bool) -> None:
        config = self.session.get(SignalSourceConfig, source_id)
        if config is not None:
            config.enabled = enabled


class SignalScoreRepository:
    def __init__(self, session: Session):
        self.session = session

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

    def get_for_ticker(self, ticker_symbol: str) -> list[SignalScore]:
        return list(self.session.scalars(select(SignalScore).where(SignalScore.ticker_symbol == ticker_symbol)))

    def get_for_tickers(self, ticker_symbols: list[str]) -> list[SignalScore]:
        return list(self.session.scalars(select(SignalScore).where(SignalScore.ticker_symbol.in_(ticker_symbols))))


class AggregateScoreRepository:
    def __init__(self, session: Session):
        self.session = session

    def upsert(
        self, ticker_symbol: str, aggregate_score: float, source_count: int, disagreement: float | None = None
    ) -> AggregateScore:
        row = self.session.get(AggregateScore, ticker_symbol)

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

    # One query for every symbol's aggregate row, instead of one query per symbol -
    # avoids N+1 when listing a whole page of candidates.
    def get_for_tickers(self, ticker_symbols: list[str]) -> dict[str, AggregateScore]:
        rows = self.session.scalars(select(AggregateScore).where(AggregateScore.ticker_symbol.in_(ticker_symbols)))
        return {row.ticker_symbol: row for row in rows}

    # Get a full board ORDER BY highest score
    def list_board(self, limit: int = 100) -> list[AggregateScore]:
        return list(
            self.session.scalars(
                select(AggregateScore).order_by(AggregateScore.aggregate_score.desc()).limit(limit)
            )
        )
