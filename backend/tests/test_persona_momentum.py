from datetime import date, timedelta

from app.signals.personas.momentum import MomentumPersona
from app.storage.market_data_access import MarketDataAccess
from app.storage.repositories import PriceBarRepository, TickerRepository


def _seed_ticker(session, symbol: str) -> None:
    TickerRepository(session).upsert(symbol, name=f"{symbol} Inc.", asset_type="stock")


def _seed_price_history(session, symbol: str, closes: list[float]) -> None:
    """closes is oldest-to-newest; get_price_history returns newest-first, so
    bars[0].close after fetching will be closes[-1]."""
    repo = PriceBarRepository(session)
    base = date(2026, 1, 1)
    for offset, close in enumerate(closes):
        bar_date = base + timedelta(days=offset)
        repo.upsert(
            ticker_symbol=symbol, bar_date=bar_date, open=close, high=close, low=close, close=close, volume=1000
        )


def test_recent_average_above_long_average_scores_bullish(test_session_factory):
    """40 older bars at 100 (the bulk of the 50-bar long average) followed by
    10 newer bars at 110 (the entire 10-bar short average) - the short window
    sits above the long window, i.e. a crossover to the upside."""
    session = test_session_factory()
    _seed_ticker(session, "UP")
    closes = [100.0] * 40 + [110.0] * 10
    _seed_price_history(session, "UP", closes)

    scores = MomentumPersona().compute_scores(["UP"], MarketDataAccess(session))

    long_sma = (40 * 100.0 + 10 * 110.0) / 50
    short_sma = 110.0
    expected_score = (short_sma - long_sma) / long_sma / 0.10
    assert len(scores) == 1
    assert scores[0].score == expected_score
    assert scores[0].score > 0
    session.close()


def test_recent_average_below_long_average_scores_bearish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "DOWN")
    closes = [100.0] * 40 + [90.0] * 10
    _seed_price_history(session, "DOWN", closes)

    scores = MomentumPersona().compute_scores(["DOWN"], MarketDataAccess(session))

    long_sma = (40 * 100.0 + 10 * 90.0) / 50
    short_sma = 90.0
    expected_score = (short_sma - long_sma) / long_sma / 0.10
    assert len(scores) == 1
    assert scores[0].score == expected_score
    assert scores[0].score < 0
    session.close()


def test_single_day_spike_does_not_dominate_the_score(test_session_factory):
    """Regression test for the raw-single-day design flaw: a one-off spike on
    just the single newest day (49 normal bars at 100, one spike bar at 150).
    Under the old design (a single raw close vs. the 50-bar SMA) this would
    have scored (150 - 101) / 101 / 0.10 = 4.85, clamped all the way to a
    maxed-out 1.0. Diluting the spike across the 10-bar short window instead
    gives short_sma = 105 (only 1/10th weight for the spike), producing a
    much smaller ~0.396 - still positive, but nowhere near maxed out."""
    session = test_session_factory()
    _seed_ticker(session, "SPIKE")
    closes = [100.0] * 49 + [150.0]
    _seed_price_history(session, "SPIKE", closes)

    scores = MomentumPersona().compute_scores(["SPIKE"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score < 0.5  # meaningfully below the 1.0 the old raw-close design would have hit
    session.close()


def test_ticker_with_fewer_than_window_bars_is_skipped(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "SHORT")
    _seed_ticker(session, "OK")
    _seed_price_history(session, "SHORT", [100.0] * 30)  # fewer than MOMENTUM_WINDOW (50)
    _seed_price_history(session, "OK", [100.0] * 50)

    scores = MomentumPersona().compute_scores(["SHORT", "OK"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].ticker == "OK"
    session.close()


def test_confidence_reflects_available_history_depth(test_session_factory):
    """Bare-minimum history (exactly the 50-bar window) should read a low
    confidence; a full 200-bar history should read full confidence - both
    computed from flat prices so the score itself stays neutral and only
    confidence differs between the two tickers."""
    session = test_session_factory()
    _seed_ticker(session, "MINI")
    _seed_ticker(session, "FULL")
    _seed_price_history(session, "MINI", [100.0] * 50)
    _seed_price_history(session, "FULL", [100.0] * 200)

    scores = MomentumPersona().compute_scores(["MINI", "FULL"], MarketDataAccess(session))
    by_ticker = {s.ticker: s for s in scores}

    assert by_ticker["MINI"].confidence == 50 / 200
    assert by_ticker["FULL"].confidence == 1.0
    session.close()
