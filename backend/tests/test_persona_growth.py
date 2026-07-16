from datetime import date

from app.signals.personas.growth import GrowthPersona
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


def test_growing_revenue_and_earnings_scores_bullish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "GROW")
    _seed_fundamentals(session, "GROW", revenue_growth_yoy=0.10, earnings_growth_yoy=0.10)

    scores = GrowthPersona().compute_scores(["GROW"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == 0.5
    assert scores[0].confidence == 1.0
    assert scores[0].rationale["growth_divergence_flag"] is False
    session.close()


def test_shrinking_revenue_and_earnings_scores_bearish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "SHRINK")
    _seed_fundamentals(session, "SHRINK", revenue_growth_yoy=-0.10, earnings_growth_yoy=-0.15)

    scores = GrowthPersona().compute_scores(["SHRINK"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == -0.625
    assert scores[0].confidence == 1.0
    session.close()


def test_ticker_missing_both_growth_fields_is_skipped(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "AAPL")
    _seed_ticker(session, "NODATA")
    _seed_fundamentals(session, "AAPL", revenue_growth_yoy=0.10, earnings_growth_yoy=0.10)
    _seed_fundamentals(session, "NODATA", dividend_yield=0.02)

    scores = GrowthPersona().compute_scores(["AAPL", "NODATA"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].ticker == "AAPL"
    session.close()


def test_only_earnings_present_uses_that_field_alone_at_half_confidence(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "PARTIAL")
    _seed_fundamentals(session, "PARTIAL", earnings_growth_yoy=0.10)

    scores = GrowthPersona().compute_scores(["PARTIAL"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == 0.5
    assert scores[0].confidence == 0.5
    session.close()


def test_implausibly_large_growth_figure_discounts_confidence_but_not_score(test_session_factory):
    """revenue_growth_yoy=0.90 is past OUTLIER_BAND (0.60) and would clamp to a full
    +1.0 score either way - this isolates that the outlier guard only ever touches
    confidence, never the score itself. earnings=0.10 is a normal, non-outlier figure
    in the same direction, so divergence does not trip here."""
    session = test_session_factory()
    _seed_ticker(session, "SPIKE")
    _seed_fundamentals(session, "SPIKE", revenue_growth_yoy=0.90, earnings_growth_yoy=0.10)

    scores = GrowthPersona().compute_scores(["SPIKE"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == 0.75  # (1.0 clamped + 0.5) / 2
    assert scores[0].confidence == 0.75  # (0.5 outlier weight + 1.0 normal weight) / 2
    session.close()


def test_sofi_style_divergence_flags_and_discounts_confidence(test_session_factory):
    """The real SoFi 2025 Q4 numbers from the design discussion: revenue +39.63% YoY
    while earnings -47.80% YoY in the same quarter (the earnings drop was an artifact
    of a one-off tax benefit inflating the prior-year base, not a real decline).
    Neither figure alone crosses OUTLIER_BAND (0.60), so this isolates the divergence
    flag as a distinct mechanism from the outlier-band guard above."""
    session = test_session_factory()
    _seed_ticker(session, "SOFI")
    _seed_fundamentals(session, "SOFI", revenue_growth_yoy=0.3963, earnings_growth_yoy=-0.4780)

    scores = GrowthPersona().compute_scores(["SOFI"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == 0.0  # (+1.0 clamped, -1.0 clamped) / 2
    assert scores[0].confidence == 0.7  # full 1.0 confidence * DIVERGENCE_CONFIDENCE_FACTOR
    assert scores[0].rationale["growth_divergence_flag"] is True
    session.close()
