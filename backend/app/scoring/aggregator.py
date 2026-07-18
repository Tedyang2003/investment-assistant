import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy.orm import Session

from app.config import settings
from app.signals.base import SignalScore, SignalSource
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


# Runs one source's compute_scores() on its own session - read-only (MarketDataAccess
# never writes), which is what makes it safe to call from multiple threads at once
# alongside the other enabled sources (see score_symbols below).
def _compute_source_scores(source: SignalSource, symbols: list[str]) -> list[SignalScore]:
    thread_session = SessionLocal()
    try:
        return source.compute_scores(symbols, MarketDataAccess(thread_session))
    finally:
        thread_session.close()


# Runs every enabled signal source over the given symbols, persists each source's
# SignalScores, then combines them per ticker into one AggregateScore. Shared by
# run_aggregation (the whole tracked universe) and run_discovery (just the new
# candidates) - the scoring logic itself doesn't care who's asking, only which
# symbols to score. One bad source (a bug, an unexpected exception) is logged
# and skipped rather than aborting the whole run - mirrors run_ingestion's
# per-ticker isolation, just at the granularity of "one source" instead of
# "one ticker", since a source scores the whole symbol batch in one call.
def score_symbols(symbols: list[str], registry: SignalSourceRegistry, session: Session) -> None:
    signal_scores = SignalScoreRepository(session)
    signal_configs = SignalSourceConfigRepository(session)
    aggregates = AggregateScoreRepository(session)

    # ticker_symbol -> list of (score, weight) contributed by enabled sources
    contributions: dict[str, list[tuple[float, float]]] = {symbol: [] for symbol in symbols}

    # Resolving which sources are enabled touches the DB (get_or_create can insert
    # a config row), so it's kept sequential on the main session, before the
    # parallel phase below.
    enabled = []
    for source in registry.list_all():
        source_id = source.metadata.source_id
        if source_id not in settings.enabled_signal_sources:
            continue
        config = signal_configs.get_or_create(source_id)
        if config.enabled:
            enabled.append((source, config))
    session.commit()

    # Each source's compute_scores() is read-only and independent of the others,
    # so they run concurrently, each with its own session (_compute_source_scores).
    # Persisting stays sequential below, on the main session - same per-source
    # commit/rollback/logging as before, just fed by results gathered in parallel.
    results: dict[str, tuple[list[SignalScore], Exception | None]] = {}
    if enabled:
        with ThreadPoolExecutor(max_workers=len(enabled)) as executor:
            future_to_source_id = {
                executor.submit(_compute_source_scores, source, symbols): source.metadata.source_id
                for source, _ in enabled
            }
            for future in as_completed(future_to_source_id):
                source_id = future_to_source_id[future]
                try:
                    results[source_id] = (future.result(), None)
                except Exception as exc:
                    results[source_id] = ([], exc)

    for source, config in enabled:
        source_id = source.metadata.source_id
        scores, error = results[source_id]

        try:
            if error is not None:
                raise error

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


def run_aggregation(registry: SignalSourceRegistry | None = None) -> None:
    if registry is None:
        registry = SignalSourceRegistry()
        register_personas(registry)

    session = SessionLocal()
    try:
        symbols = [t.symbol for t in TickerRepository(session).list_active()]
        score_symbols(symbols, registry, session)
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_aggregation()
