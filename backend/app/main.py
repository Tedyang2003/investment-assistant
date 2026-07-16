from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.jobs.ingest import run_ingestion
from app.schemas import PriceBarOut, SignalScoreOut, SignalSourceOut, TickerBoardRow, TickerDetail
from app.scoring.aggregator import run_aggregation
from app.signals.personas import register_personas
from app.signals.registry import SignalSourceRegistry
from app.storage.database import SessionLocal
from app.storage.market_data_access import MarketDataAccess
from app.storage.repositories import (
    AggregateScoreRepository,
    SignalScoreRepository,
    SignalSourceConfigRepository,
    TickerRepository,
)

app = FastAPI(title="Investment Assistant API")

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
        rows = []
        for entry in AggregateScoreRepository(session).list_board():
            ticker = tickers.get(entry.ticker_symbol)
            if ticker is None:
                continue
            rows.append(
                TickerBoardRow(
                    symbol=ticker.symbol,
                    name=ticker.name,
                    asset_type=ticker.asset_type,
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


@app.post("/api/ingest")
def trigger_ingest() -> dict[str, str]:
    run_ingestion()
    return {"status": "ok"}


@app.post("/api/scores/recompute")
def trigger_recompute() -> dict[str, str]:
    run_aggregation()
    return {"status": "ok"}
