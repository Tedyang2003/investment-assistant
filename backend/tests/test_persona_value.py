from datetime import date

from app.signals.personas.value import ValuePersona
from app.storage.market_data_access import MarketDataAccess
from app.storage.repositories import FundamentalsSnapshotRepository, TickerRepository


def _seed_ticker(session, symbol: str) -> None:
    TickerRepository(session).upsert(symbol, name=f"{symbol} Inc.", asset_type="stock")


def _seed_fundamentals(session, symbol: str, **fields) -> None:
    defaults = dict(
        pe_ratio=None,
        pb_ratio=None,
        dividend_yield=None,
        debt_to_equity=None,
        revenue_growth_yoy=None,
        earnings_growth_yoy=None,
        market_cap=None,
    )
    defaults.update(fields)
    FundamentalsSnapshotRepository(session).upsert(symbol, as_of=date(2026, 7, 13), **defaults)


def test_cheap_ticker_with_no_leverage_concern_scores_bullish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "CHEAP")
    _seed_fundamentals(session, "CHEAP", pe_ratio=8.0, pb_ratio=1.0, debt_to_equity=0.5)

    scores = ValuePersona().compute_scores(["CHEAP"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score > 0.5
    assert scores[0].rationale["tempered"] is False
    session.close()


def test_expensive_and_leveraged_ticker_scores_bearish_and_is_not_dampened(test_session_factory):
    """Regression test for the tempering-sign bug: multiplying an already-negative
    score by 0.7 would have pulled it toward neutral, making a stock that's both
    overpriced AND over-leveraged look less alarming than just overpriced. The
    dampening must only ever apply to a positive (cheap-looking) score."""
    session = test_session_factory()
    _seed_ticker(session, "RISKY")
    _seed_fundamentals(session, "RISKY", pe_ratio=45.0, pb_ratio=9.0, debt_to_equity=3.0)

    scores = ValuePersona().compute_scores(["RISKY"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == -1.0
    assert scores[0].rationale["tempered"] is False
    session.close()


def test_cheap_but_leveraged_ticker_is_dampened_toward_neutral(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "LEVERED")
    _seed_fundamentals(session, "LEVERED", pe_ratio=8.0, pb_ratio=1.0, debt_to_equity=2.5)

    scores = ValuePersona().compute_scores(["LEVERED"], MarketDataAccess(session))

    undampened = ((15.0 - 8.0) / 15.0 + (3.0 - 1.0) / 3.0) / 2
    assert len(scores) == 1
    assert scores[0].score == undampened * 0.7
    assert scores[0].rationale["tempered"] is True
    session.close()


def test_ticker_missing_both_pe_and_pb_is_skipped(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "AAPL")
    _seed_ticker(session, "NODATA")
    _seed_fundamentals(session, "AAPL", pe_ratio=10.0, pb_ratio=2.0)
    _seed_fundamentals(session, "NODATA", dividend_yield=0.02)

    scores = ValuePersona().compute_scores(["AAPL", "NODATA"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].ticker == "AAPL"
    session.close()
