import logging
from dataclasses import dataclass

from app.config import settings
from app.ingestion.provider import DataProvider, ProviderFundamentals, ProviderPriceBar, ProviderTickerMetadata
from app.ingestion.yfinance_provider import YFinanceDataProvider
from app.storage.database import SessionLocal
from app.storage.repositories import FundamentalsSnapshotRepository, PriceBarRepository, TickerRepository

logger = logging.getLogger(__name__)


# Raw provider output for one symbol, not yet written anywhere - the boundary
# between the network-bound fetch phase (safe to run concurrently, see
# run_discovery) and the DB-bound persist phase (kept sequential).
@dataclass
class FetchedSymbolData:
    metadata: ProviderTickerMetadata | None
    price_bars: list[ProviderPriceBar]
    fundamentals: ProviderFundamentals | None


# The three network calls for one symbol. No DB access at all - purely a
# provider round-trip, which is what makes it safe to call from multiple
# threads at once (see run_discovery's ThreadPoolExecutor usage).
def fetch_symbol_data(symbol: str, provider: DataProvider) -> FetchedSymbolData:
    metadata = provider.get_ticker_metadata(symbol)
    if metadata is None:
        return FetchedSymbolData(metadata=None, price_bars=[], fundamentals=None)

    price_bars = provider.get_price_history(symbol)
    fundamentals = provider.get_fundamentals(symbol)
    return FetchedSymbolData(metadata=metadata, price_bars=price_bars, fundamentals=fundamentals)


# Writes already-fetched data for one symbol. No provider/network access at all -
# purely repository upserts, so it must stay on the caller's single session/thread.
# Returns False if the fetch found no metadata (nothing is persisted in that case).
def persist_symbol_data(
    symbol: str,
    fetched: FetchedSymbolData,
    tickers: TickerRepository,
    price_bars: PriceBarRepository,
    fundamentals: FundamentalsSnapshotRepository,
    *,
    origin: str = "configured",
    is_active: bool = True,
) -> bool:
    if fetched.metadata is None:
        return False

    tickers.upsert(
        symbol=symbol,
        name=fetched.metadata.name,
        asset_type=fetched.metadata.asset_type,
        exchange=fetched.metadata.exchange,
        origin=origin,
        is_active=is_active,
    )

    for bar in fetched.price_bars:
        price_bars.upsert(
            ticker_symbol=symbol,
            bar_date=bar.date,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
        )

    if fetched.fundamentals is not None:
        fundamentals.upsert(
            ticker_symbol=symbol,
            as_of=fetched.fundamentals.as_of,
            pe_ratio=fetched.fundamentals.pe_ratio,
            pb_ratio=fetched.fundamentals.pb_ratio,
            dividend_yield=fetched.fundamentals.dividend_yield,
            debt_to_equity=fetched.fundamentals.debt_to_equity,
            revenue_growth_yoy=fetched.fundamentals.revenue_growth_yoy,
            earnings_growth_yoy=fetched.fundamentals.earnings_growth_yoy,
            market_cap=fetched.fundamentals.market_cap,
        )

    return True


# Fetches + persists one symbol's metadata, price history, and fundamentals.
# Shared by run_ingestion (the tracked universe) and run_discovery (candidate
# tickers) - both need the same fetch-and-persist sequence, just for different
# symbol lists and origin/is_active values. Just fetch_symbol_data followed by
# persist_symbol_data - kept as one call for callers that don't need to
# parallelize the fetch (run_ingestion's list is small; the promote endpoint
# only ever does one symbol).
def ingest_symbol(
    symbol: str,
    provider: DataProvider,
    tickers: TickerRepository,
    price_bars: PriceBarRepository,
    fundamentals: FundamentalsSnapshotRepository,
    *,
    origin: str = "configured",
    is_active: bool = True,
) -> bool:
    fetched = fetch_symbol_data(symbol, provider)
    return persist_symbol_data(symbol, fetched, tickers, price_bars, fundamentals, origin=origin, is_active=is_active)


# Refreshes price history and fundamentals for the tracked universe: is_active
# in the DB, full stop - see TickerRepository.promote/untrack. settings.ticker_universe
# is only ever consulted to seed symbols that have genuinely never been seen before;
# once a ticker exists in the DB, removing it from .env has no effect. One bad
# ticker (network error, delisted symbol, etc.) is logged and skipped rather than
# aborting the whole run.
def run_ingestion(provider: DataProvider | None = None) -> None:
    provider = provider or YFinanceDataProvider()
    session = SessionLocal()

    try:
        tickers = TickerRepository(session)
        price_bars = PriceBarRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)

        known_symbols = tickers.list_known_symbols()
        seed_symbols = [s for s in settings.ticker_universe if s not in known_symbols]
        universe = [t.symbol for t in tickers.list_active()] + seed_symbols

        for symbol in universe:
            try:
                if not ingest_symbol(symbol, provider, tickers, price_bars, fundamentals, origin="configured"):
                    logger.warning("Skipping %s: no ticker metadata available", symbol)
                    continue

                session.commit()
                logger.info("Ingested %s", symbol)
            except Exception:
                session.rollback()
                logger.exception("Failed to ingest %s", symbol)
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_ingestion()
