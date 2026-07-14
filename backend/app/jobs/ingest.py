import logging

from app.config import settings
from app.ingestion.provider import DataProvider
from app.ingestion.yfinance_provider import YFinanceDataProvider
from app.storage.database import SessionLocal
from app.storage.repositories import FundamentalsSnapshotRepository, PriceBarRepository, TickerRepository

logger = logging.getLogger(__name__)


# Fetches + persists price history and fundamentals for the configured ticker
# universe. One bad ticker (network error, delisted symbol, etc.) is logged
# and skipped rather than aborting the whole run.
def run_ingestion(provider: DataProvider | None = None) -> None:
    provider = provider or YFinanceDataProvider()
    session = SessionLocal()

    try:
        tickers = TickerRepository(session)
        price_bars = PriceBarRepository(session)
        fundamentals = FundamentalsSnapshotRepository(session)

        for symbol in settings.ticker_universe:
            try:
                metadata = provider.get_ticker_metadata(symbol)
                if metadata is None:
                    logger.warning("Skipping %s: no ticker metadata available", symbol)
                    continue

                tickers.upsert(
                    symbol=symbol, name=metadata.name, asset_type=metadata.asset_type, exchange=metadata.exchange
                )

                for bar in provider.get_price_history(symbol):
                    price_bars.upsert(
                        ticker_symbol=symbol,
                        bar_date=bar.date,
                        open=bar.open,
                        high=bar.high,
                        low=bar.low,
                        close=bar.close,
                        volume=bar.volume,
                    )

                snapshot = provider.get_fundamentals(symbol)
                if snapshot is not None:
                    fundamentals.upsert(
                        ticker_symbol=symbol,
                        as_of=snapshot.as_of,
                        pe_ratio=snapshot.pe_ratio,
                        pb_ratio=snapshot.pb_ratio,
                        dividend_yield=snapshot.dividend_yield,
                        debt_to_equity=snapshot.debt_to_equity,
                        revenue_growth_yoy=snapshot.revenue_growth_yoy,
                        earnings_growth_yoy=snapshot.earnings_growth_yoy,
                        market_cap=snapshot.market_cap,
                    )

                session.commit()
                logger.info("Ingested %s", symbol)
            except Exception:
                session.rollback()
                logger.exception("Failed to ingest %s", symbol)

        tickers.deactivate_not_in(settings.ticker_universe)
        session.commit()
    finally:
        session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_ingestion()
