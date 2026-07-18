import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from app.config import settings
from app.discovery.nasdaq_provider import NasdaqScreenerProvider
from app.discovery.provider import DiscoveryCriteria, DiscoveryProvider
from app.ingestion.provider import DataProvider
from app.ingestion.yfinance_provider import YFinanceDataProvider
from app.jobs.ingest import FetchedSymbolData, fetch_symbol_data, persist_symbol_data
from app.scoring.aggregator import score_symbols
from app.signals.personas import register_personas
from app.signals.registry import SignalSourceRegistry
from app.storage.database import SessionLocal
from app.storage.repositories import FundamentalsSnapshotRepository, PriceBarRepository, TickerRepository

logger = logging.getLogger(__name__)


# Screens for ticker candidates the DB has never seen before (tracked, untracked-
# configured, and already-pending candidates are all "known" and skipped outright)
# and ingests + scores up to max_candidates of them, leaving them inactive
# (origin="discovered") for a human to promote via the API - see
# TickerRepository.promote(). Only ever adds new symbols - it never re-touches a
# candidate once it's known, so repeat runs make progress into unexplored territory
# instead of exhausting max_candidates re-confirming names already found. Filtering
# what's already in the pending pool (by market cap, etc.) is GET
# /api/discovery/candidates's job, not this job's. One bad candidate is logged and
# skipped, same isolation pattern as run_ingestion.
def run_discovery(
    discovery_provider: DiscoveryProvider | None = None,
    data_provider: DataProvider | None = None,
    registry: SignalSourceRegistry | None = None,
    criteria: DiscoveryCriteria | None = None,
) -> None:
    discovery_provider = discovery_provider or NasdaqScreenerProvider()
    data_provider = data_provider or YFinanceDataProvider()
    if registry is None:
        registry = SignalSourceRegistry()
        register_personas(registry)
    if criteria is None:
        criteria = DiscoveryCriteria(
            min_market_cap=settings.discovery_min_market_cap,
            max_candidates=settings.discovery_max_candidates,
        )

    session = SessionLocal()
    try:
        tickers = TickerRepository(session)
        price_bars = PriceBarRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)

        candidates = discovery_provider.find_candidates(criteria)

        # Only genuinely new symbols count toward this run's budget - anything already
        # known in any form is skipped before the cap is applied, not after, so repeat
        # runs actually reach further down the list instead of re-spending the whole
        # budget on names already found.
        new_candidates = [c for c in candidates if tickers.get(c.symbol) is None][: criteria.max_candidates]

        # Fetching is network-bound (yfinance round-trips per symbol) with no DB
        # access at all, so it's safe - and much faster - to run concurrently across
        # candidates. Persisting stays sequential below: SQLite writes need to
        # serialize anyway, and per-candidate isolation is easiest to reason about
        # one commit at a time. A fetch failure is captured here and re-raised in
        # the sequential loop, so it still hits the same log-and-skip path as before.
        fetched_by_symbol: dict[str, FetchedSymbolData | Exception] = {}
        if new_candidates:
            with ThreadPoolExecutor(max_workers=settings.discovery_fetch_workers) as executor:
                future_to_symbol = {
                    executor.submit(fetch_symbol_data, c.symbol, data_provider): c.symbol for c in new_candidates
                }
                for future in as_completed(future_to_symbol):
                    symbol = future_to_symbol[future]
                    try:
                        fetched_by_symbol[symbol] = future.result()
                    except Exception as exc:
                        fetched_by_symbol[symbol] = exc

        scored_symbols = []
        for candidate in new_candidates:
            symbol = candidate.symbol
            try:
                fetched = fetched_by_symbol[symbol]
                if isinstance(fetched, Exception):
                    raise fetched

                if not persist_symbol_data(
                    symbol, fetched, tickers, price_bars, fundamentals, origin="discovered", is_active=False
                ):
                    logger.warning("Skipping candidate %s: no ticker metadata available", symbol)
                    continue

                session.commit()
                scored_symbols.append(symbol)
                logger.info("Ingested discovery candidate %s", symbol)
            except Exception:
                session.rollback()
                logger.exception("Failed to ingest discovery candidate %s", symbol)

        if scored_symbols:
            score_symbols(scored_symbols, registry, session)
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_discovery()
