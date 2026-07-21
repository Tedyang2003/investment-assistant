import math
from datetime import date

import yfinance as yf

from app.ingestion.provider import DataProvider, ProviderFundamentals, ProviderPriceBar, ProviderTickerMetadata

# yfinance quoteType values we treat as ETFs; anything else falls back to "stock".
_ETF_QUOTE_TYPES = {"ETF"}


# Concrete DataProvider backed by the yfinance library. Ingestion code depends
# only on DataProvider - this class is the one place yfinance's API surface
# (history() DataFrame shape, .info dict keys) is allowed to leak in.
class YFinanceDataProvider(DataProvider):
    def get_ticker_metadata(self, ticker_symbol: str) -> ProviderTickerMetadata | None:
        info = yf.Ticker(ticker_symbol).info

        if not info or info.get("regularMarketPrice") is None:
            return None

        name = info.get("shortName") or info.get("longName") or ticker_symbol
        quote_type = info.get("quoteType", "")
        asset_type = "etf" if quote_type in _ETF_QUOTE_TYPES else "stock"

        return ProviderTickerMetadata(name=name, asset_type=asset_type, exchange=info.get("exchange"))

    def get_price_history(self, ticker_symbol: str, lookback_days: int = 365) -> list[ProviderPriceBar]:
        history = yf.Ticker(ticker_symbol).history(period=f"{lookback_days}d")

        bars = []
        for row_date, row in history.iterrows():
            open_, high, low, close = float(row["Open"]), float(row["High"]), float(row["Low"]), float(row["Close"])

            # yfinance sometimes returns NaN OHLC for a data-gap day (common on thin/
            # OTC-adjacent tickers) - Python's sqlite3 driver silently binds NaN as
            # NULL, which then fails price_bars' NOT NULL columns. Skip the bar
            # entirely rather than persist a meaningless price for that day.
            if math.isnan(open_) or math.isnan(high) or math.isnan(low) or math.isnan(close):
                continue

            bars.append(
                ProviderPriceBar(
                    date=row_date.date(), open=open_, high=high, low=low, close=close, volume=int(row["Volume"])
                )
            )
        return bars

    def get_fundamentals(self, ticker_symbol: str) -> ProviderFundamentals | None:
        info = yf.Ticker(ticker_symbol).info

        # yfinance returns a near-empty dict for delisted/invalid symbols instead
        # of raising - treat that as "no fundamentals available".
        if not info or info.get("regularMarketPrice") is None:
            return None

        # yfinance's debtToEquity is a percentage (e.g. 79.5 meaning 79.5%, a
        # 0.795 ratio), not a plain ratio - confirmed against totalDebt /
        # (bookValue * sharesOutstanding). Persona code (ValuePersona's
        # DEBT_TO_EQUITY_TEMPER_THRESHOLD) assumes a plain ratio like
        # pe_ratio/pb_ratio, so this must be normalized here, at the one
        # place yfinance's raw field shapes are allowed to leak in.
        raw_debt_to_equity = info.get("debtToEquity")
        debt_to_equity = raw_debt_to_equity / 100 if raw_debt_to_equity is not None else None

        # Same percentage-vs-fraction issue as debtToEquity: yfinance's
        # dividendYield is percentage-point scaled (0.33 meaning 0.33%).
        # Confirmed against trailingAnnualDividendYield, which is the same
        # real yield already expressed as a fraction (0.0032). Normalized
        # here so dividend_yield is a fraction like revenue/earnings growth,
        # for whichever future persona reads it first.
        raw_dividend_yield = info.get("dividendYield")
        dividend_yield = raw_dividend_yield / 100 if raw_dividend_yield is not None else None

        return ProviderFundamentals(
            as_of=date.today(),
            pe_ratio=info.get("trailingPE"),
            pb_ratio=info.get("priceToBook"),
            dividend_yield=dividend_yield,
            debt_to_equity=debt_to_equity,
            revenue_growth_yoy=info.get("revenueGrowth"),
            earnings_growth_yoy=info.get("earningsGrowth"),
            market_cap=info.get("marketCap"),
        )
