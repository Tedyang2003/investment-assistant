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
from sqlalchemy.orm import Session
logger = logging.getLogger(__name__)


def _ingest_symbols(
    symbols: list[str],
    data_provider: DataProvider, 
    tickers: TickerRepository, 
    price_bars: PriceBarRepository,
    fundamentals: FundamentalsSnapshotRepository, 
    session: Session,
) -> list[str]:
    """Fetches `symbols` concurrently (network-bound, no DB access - safe across
    threads) then persists sequentially on the caller's session (SQLite writes need
    to serialize anyway). One bad symbol is logged and skipped, not fatal to the
    batch. Shared by run_discovery (brand-new candidates) and
    refresh_discovery_candidates (existing candidates due for a refresh) - both need
    the same fetch/persist/isolate pattern, just for a different source symbol list.
    Returns the symbols that were actually persisted, ready to be scored."""
    fetched_by_symbol: dict[str, FetchedSymbolData | Exception] = {}
    if symbols: 
        with ThreadPoolExecutor(max_workers=settings.discovery_fetch_workers) as executor: 
            future_to_symbol = {
                executor.submit(fetch_symbol_data, symbol, data_provider): symbol for symbol in symbols
            }
        
            for future in as_completed(future_to_symbol):
                symbol = future_to_symbol[future]
                try: 
                    fetched_by_symbol[symbol] =  future.result()
                except Exception as exc: 
                    fetched_by_symbol[symbol] = exc

    persisted_symbols = []
    for symbol in symbols: 
        try: 
            fetched = fetched_by_symbol[symbol]

            if isinstance(fetched, Exception):
                raise fetched

            # Prevent silent flipping of promotion
            existing = tickers.get(symbol)
            is_active = existing.is_active if existing is not None else False
            
            if not persist_symbol_data(symbol, fetched, tickers, price_bars, fundamentals, origin="discovered", is_active=is_active):
                logger.warning(f"Skipping candidate {symbol}: no ticker metadata found")
                continue

            session.commit()
            persisted_symbols.append(symbol)
            logger.info(f"Ingested Discovery Candidate {symbol}")
        except Exception: 
            session.rollback()
            logger.exception(f"Failed to ingest discovery candidate {symbol}")
        
    return persisted_symbols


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

        new_symbols = [c.symbol for c in candidates if tickers.get(c.symbol) is None][ : criteria.max_candidates]
        scored_symbols = _ingest_symbols(new_symbols, data_provider, tickers, price_bars, fundamentals, session)

        if scored_symbols:
            score_symbols(scored_symbols, registry, session)
    finally:
        session.close()



def refresh_discovery_candidates(
    data_provider: DataProvider | None = None, 
    registry: SignalSourceRegistry | None = None, 
    batch_size: int | None = None,
) -> None:
    data_provider = data_provider or YFinanceDataProvider()
    if registry is None: 
        registry = SignalSourceRegistry()
        register_personas(registry)
    batch_size = batch_size if batch_size is not None else settings.discovery_refresh_batch_size

    session = SessionLocal()
    try: 
        tickers = TickerRepository(session)
        price_bars = PriceBarRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)

        stale_symbols = [t.symbol for t in tickers.list_stale_discovered_candidates(batch_size)]
        refreshed_symbols = _ingest_symbols(stale_symbols, data_provider, tickers, price_bars, fundamentals, session)
        if refreshed_symbols:
            score_symbols(refreshed_symbols, registry, session)
    finally: 
        session.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_discovery()
    refresh_discovery_candidates()
