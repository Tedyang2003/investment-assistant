import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.discovery.provider import DiscoveryCriteria
from app.ingestion.yfinance_provider import YFinanceDataProvider
from app.jobs.discover import run_discovery
from app.jobs.ingest import ingest_symbol, run_ingestion
from app.schemas import (
    DiscoveryCandidateOut,
    DiscoveryRequest,
    PriceBarOut,
    SignalScoreOut,
    SignalSourceOut,
    TickerBoardRow,
    TickerDetail,
)
from app.scoring.aggregator import run_aggregation, score_symbols
from app.signals.personas import register_personas
from app.signals.registry import SignalSourceRegistry
from app.storage.database import SessionLocal
from app.storage.market_data_access import MarketDataAccess
from app.storage.repositories import (
    AggregateScoreRepository,
    FundamentalsSnapshotRepository,
    PriceBarRepository,
    SignalScoreRepository,
    SignalSourceConfigRepository,
    TickerRepository,
)

from contextlib import asynccontextmanager
from app import scheduler

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app:FastAPI):
    scheduler.start()
    yield
    scheduler.stop()

app = FastAPI(title="Investment Assistant API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Registered once at import time - the set of known sources is fixed code,
# not per-request state. Only weight/enabled (SignalSourceConfig) is dynamic.
_registry = SignalSourceRegistry()
register_personas(_registry)


def _display_name_for(source_id: str) -> str:
    source = _registry.get(source_id)
    return source.metadata.display_name if source is not None else source_id


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/tickers", response_model=list[TickerBoardRow])
def list_tickers() -> list[TickerBoardRow]:
    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)
        price_bars = PriceBarRepository(session)

        board = AggregateScoreRepository(session).list_board()
        symbols = [entry.ticker_symbol for entry in board]
        fundamentals_by_symbol = fundamentals.get_latest_for_tickers(symbols)
        latest_bars_by_symbol = price_bars.get_latest_for_tickers(symbols)

        rows = []
        for entry in board:
            ticker = tickers.get(entry.ticker_symbol)
            if ticker is None or not ticker.is_active:
                continue
            latest_fundamentals = fundamentals_by_symbol.get(entry.ticker_symbol)
            latest_bar = latest_bars_by_symbol.get(entry.ticker_symbol)
            rows.append(
                TickerBoardRow(
                    symbol=ticker.symbol,
                    name=ticker.name,
                    asset_type=ticker.asset_type,
                    exchange=ticker.exchange,
                    market_cap=latest_fundamentals.market_cap if latest_fundamentals is not None else None,
                    current_price=latest_bar.close if latest_bar is not None else None,
                    aggregate_score=entry.aggregate_score,
                    source_count=entry.source_count,
                    disagreement=entry.disagreement,
                    computed_at=entry.computed_at,
                )
            )
        return rows
    finally:
        session.close()


@app.get("/api/tickers/{symbol}", response_model=TickerDetail)
def get_ticker_detail(symbol: str) -> TickerDetail:
    session = SessionLocal()
    try:
        ticker = TickerRepository(session).get(symbol)
        if ticker is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticker '{symbol}'")

        aggregate = AggregateScoreRepository(session).get(symbol)
        scores = SignalScoreRepository(session).get_for_ticker(symbol)
        price_history = MarketDataAccess(session).get_price_history(symbol)

        return TickerDetail(
            symbol=ticker.symbol,
            name=ticker.name,
            asset_type=ticker.asset_type,
            aggregate_score=aggregate.aggregate_score if aggregate is not None else None,
            source_count=aggregate.source_count if aggregate is not None else 0,
            disagreement=aggregate.disagreement if aggregate is not None else None,
            scores=[
                SignalScoreOut(
                    source_id=row.source_id,
                    display_name=_display_name_for(row.source_id),
                    score=row.score,
                    confidence=row.confidence,
                    rationale=row.rationale,
                    computed_at=row.computed_at,
                    stale=row.stale,
                )
                for row in scores
            ],
            price_history=[
                PriceBarOut(
                    date=bar.date, open=bar.open, high=bar.high, low=bar.low, close=bar.close, volume=bar.volume
                )
                for bar in price_history
            ],
        )
    finally:
        session.close()


@app.post("/api/tickers/{symbol}/promote")
def promote_ticker(symbol: str) -> dict[str, str]:
    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        ticker = tickers.get(symbol)
        if ticker is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticker '{symbol}'")
        if ticker.origin != "discovered":
            raise HTTPException(status_code=400, detail=f"'{symbol}' is not a discovery candidate")
        if ticker.is_active:
            raise HTTPException(status_code=400, detail=f"'{symbol}' is already tracked")

        tickers.promote(symbol)
        session.commit()

        # Refresh with current data right away rather than leaving the board showing
        # whatever discovery last fetched until the next scheduled /api/ingest. A
        # failure here doesn't undo the promotion - it just falls back to that next run.
        try:
            price_bars = PriceBarRepository(session)
            fundamentals = FundamentalsSnapshotRepository(session)
            if ingest_symbol(symbol, YFinanceDataProvider(), tickers, price_bars, fundamentals, is_active=True):
                session.commit()
                score_symbols([symbol], _registry, session)
            else:
                logger.warning("Promoted %s but the refresh found no metadata", symbol)
        except Exception:
            session.rollback()
            logger.exception("Promoted %s but the immediate refresh failed; will retry on next /api/ingest", symbol)

        return {"status": "ok"}
    finally:
        session.close()


@app.post("/api/tickers/{symbol}/untrack")
def untrack_ticker(symbol: str) -> dict[str, str]:
    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        ticker = tickers.get(symbol)
        if ticker is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticker '{symbol}'")
        if not ticker.is_active:
            raise HTTPException(status_code=400, detail=f"'{symbol}' is not currently tracked")

        tickers.untrack(symbol)
        session.commit()
        return {"status": "ok"}
    finally:
        session.close()


@app.get("/api/signal-sources", response_model=list[SignalSourceOut])
def list_signal_sources() -> list[SignalSourceOut]:
    session = SessionLocal()
    try:
        configs = SignalSourceConfigRepository(session)
        result = []
        for source in _registry.list_all():
            config = configs.get_or_create(source.metadata.source_id)
            result.append(
                SignalSourceOut(
                    source_id=source.metadata.source_id,
                    display_name=source.metadata.display_name,
                    category=source.metadata.category,
                    description=source.metadata.description,
                    version=source.metadata.version,
                    enabled=config.enabled,
                    weight=config.weight,
                )
            )
        session.commit()
        return result
    finally:
        session.close()


@app.get("/api/discovery/candidates", response_model=list[DiscoveryCandidateOut])
def list_discovery_candidates(min_market_cap: float | None = None) -> list[DiscoveryCandidateOut]:
    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        aggregates = AggregateScoreRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)
        price_bars = PriceBarRepository(session)

        candidates = tickers.list_discovered_candidates()
        symbols = [ticker.symbol for ticker in candidates]
        aggregates_by_symbol = aggregates.get_for_tickers(symbols)
        fundamentals_by_symbol = fundamentals.get_latest_for_tickers(symbols)
        latest_bars_by_symbol = price_bars.get_latest_for_tickers(symbols)

        rows = []
        for ticker in candidates:
            aggregate = aggregates_by_symbol.get(ticker.symbol)
            latest_fundamentals = fundamentals_by_symbol.get(ticker.symbol)
            latest_bar = latest_bars_by_symbol.get(ticker.symbol)
            market_cap = latest_fundamentals.market_cap if latest_fundamentals is not None else None

            # Live view filter over the existing pool - doesn't touch what's stored,
            # doesn't require a rescan. A candidate with unknown market cap can't be
            # confirmed to clear the floor, so it's hidden while a floor is set.
            if min_market_cap is not None and (market_cap is None or market_cap < min_market_cap):
                continue

            rows.append(
                DiscoveryCandidateOut(
                    symbol=ticker.symbol,
                    name=ticker.name,
                    asset_type=ticker.asset_type,
                    exchange=ticker.exchange,
                    market_cap=market_cap,
                    current_price=latest_bar.close if latest_bar is not None else None,
                    aggregate_score=aggregate.aggregate_score if aggregate is not None else None,
                    source_count=aggregate.source_count if aggregate is not None else 0,
                    disagreement=aggregate.disagreement if aggregate is not None else None,
                    discovered_at=ticker.created_at,
                )
            )

        # Highest score first; candidates with no score yet (e.g. scoring failed) sort last.
        rows.sort(key=lambda r: (r.aggregate_score is None, -(r.aggregate_score or 0)))
        return rows
    finally:
        session.close()


@app.post("/api/discovery")
def trigger_discovery(request: DiscoveryRequest | None = None) -> dict[str, str]:
    criteria = DiscoveryCriteria(
        min_market_cap=(
            request.min_market_cap if request and request.min_market_cap is not None else settings.discovery_min_market_cap
        ),
        exchange=request.exchange if request else None,
        max_candidates=(
            request.max_candidates if request and request.max_candidates is not None else settings.discovery_max_candidates
        ),
    )
    run_discovery(criteria=criteria)
    return {"status": "ok"}


@app.post("/api/ingest")
def trigger_ingest() -> dict[str, str]:
    run_ingestion()
    return {"status": "ok"}


@app.post("/api/scores/recompute")
def trigger_recompute() -> dict[str, str]:
    run_aggregation()
    return {"status": "ok"}
