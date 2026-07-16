import logging

from app.config import settings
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

logger = logging.getLogger(__name__)


# Runs every enabled signal source over the active ticker universe, persists
# each source's SignalScores, then combines them per ticker into one
# AggregateScore. One bad source (a bug, an unexpected exception) is logged
# and skipped rather than aborting the whole run - mirrors run_ingestion's
# per-ticker isolation, just at the granularity of "one source" instead of
# "one ticker", since a source scores the whole ticker batch in one call.
def run_aggregation(registry: SignalSourceRegistry | None = None) -> None:
    if registry is None:
        registry = SignalSourceRegistry()
        register_personas(registry)

    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        signal_scores = SignalScoreRepository(session)
        signal_configs = SignalSourceConfigRepository(session)
        aggregates = AggregateScoreRepository(session)
        data_access = MarketDataAccess(session)

        symbols = [t.symbol for t in tickers.list_active()]

        # ticker_symbol -> list of (score, weight) contributed by enabled sources
        contributions: dict[str, list[tuple[float, float]]] = {symbol: [] for symbol in symbols}

        for source in registry.list_all():
            source_id = source.metadata.source_id
            if source_id not in settings.enabled_signal_sources:
                continue

            config = signal_configs.get_or_create(source_id)
            if not config.enabled:
                continue

            try:
                scores = source.compute_scores(symbols, data_access)
                for result in scores:
                    signal_scores.upsert(
                        ticker_symbol=result.ticker,
                        source_id=result.source_id,
                        score=result.score,
                        confidence=result.confidence,
                        rationale=result.rationale,
                        stale=result.stale,
                    )
                    contributions[result.ticker].append((result.score, config.weight))
                session.commit()
                logger.info("Computed %s scores from %s", len(scores), source_id)
            except Exception:
                session.rollback()
                logger.exception("Signal source %s failed, skipping", source_id)

        for symbol, contributed in contributions.items():
            if not contributed:
                continue

            weighted_sum = sum(score * weight for score, weight in contributed)
            total_weight = sum(weight for _, weight in contributed)
            aggregate_score = weighted_sum / total_weight
            source_count = len(contributed)
            disagreement = None
            if source_count >= 2:
                scores_only = [score for score, _ in contributed]
                disagreement = max(scores_only) - min(scores_only)

            aggregates.upsert(
                ticker_symbol=symbol,
                aggregate_score=aggregate_score,
                source_count=source_count,
                disagreement=disagreement,
            )

        session.commit()
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_aggregation()
