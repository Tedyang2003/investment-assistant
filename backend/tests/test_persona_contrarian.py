from datetime import date, timedelta

from app.signals.personas.contrarian import ContrarianPersona
from app.storage.market_data_access import MarketDataAccess
from app.storage.repositories import PriceBarRepository, TickerRepository


def _seed_ticker(session, symbol: str) -> None:
    TickerRepository(session).upsert(symbol, name=f"{symbol} Inc.", asset_type="stock")


def _seed_price_history(session, symbol: str, closes: list[float]) -> None:
    """closes is oldest-to-newest; get_price_history returns newest-first, so
    bars[0].close after fetching will be closes[-1], and bars[5].close (the
    5-trading-day lookback point) will be closes[-6]."""
    repo = PriceBarRepository(session)
    base = date(2026, 1, 1)
    for offset, close in enumerate(closes):
        bar_date = base + timedelta(days=offset)
        repo.upsert(
            ticker_symbol=symbol, bar_date=bar_date, open=close, high=close, low=close, close=close, volume=1000
        )


def test_sharp_drop_scores_bullish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "DIP")
    # 6 bars: minimum needed (5-day lookback + today). Only the oldest (lookback)
    # and newest (latest) closes matter to the formula.
    closes = [100.0, 100.0, 100.0, 100.0, 100.0, 95.0]
    _seed_price_history(session, "DIP", closes)

    scores = ContrarianPersona().compute_scores(["DIP"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == 0.625  # -(-0.05 / 0.08)
    assert scores[0].score > 0
    session.close()


def test_sharp_rally_scores_bearish(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "RALLY")
    closes = [100.0, 100.0, 100.0, 100.0, 100.0, 105.0]
    _seed_price_history(session, "RALLY", closes)

    scores = ContrarianPersona().compute_scores(["RALLY"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == -0.625  # -(0.05 / 0.08)
    assert scores[0].score < 0
    session.close()


def test_extreme_rally_clamps_to_max_bearish_score(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "SPIKE")
    closes = [100.0, 100.0, 100.0, 100.0, 100.0, 120.0]  # +20% - well past the 8% anchor
    _seed_price_history(session, "SPIKE", closes)

    scores = ContrarianPersona().compute_scores(["SPIKE"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].score == -1.0
    session.close()


def test_ticker_with_fewer_than_lookback_plus_one_bars_is_skipped(test_session_factory):
    session = test_session_factory()
    _seed_ticker(session, "SHORT")
    _seed_ticker(session, "OK")
    _seed_price_history(session, "SHORT", [100.0] * 3)  # fewer than LOOKBACK_WINDOW + 1 (6)
    _seed_price_history(session, "OK", [100.0] * 6)

    scores = ContrarianPersona().compute_scores(["SHORT", "OK"], MarketDataAccess(session))

    assert len(scores) == 1
    assert scores[0].ticker == "OK"
    session.close()


def test_confidence_reflects_available_history_depth(test_session_factory):
    """Bare-minimum history (exactly 6 bars) should read low confidence; a
    full 60-bar history should read full confidence - both computed from
    flat prices so the score itself stays neutral and only confidence
    differs between the two tickers."""
    session = test_session_factory()
    _seed_ticker(session, "MINI")
    _seed_ticker(session, "FULL")
    _seed_price_history(session, "MINI", [100.0] * 6)
    _seed_price_history(session, "FULL", [100.0] * 60)

    scores = ContrarianPersona().compute_scores(["MINI", "FULL"], MarketDataAccess(session))
    by_ticker = {s.ticker: s for s in scores}

    assert by_ticker["MINI"].confidence == 6 / 60
    assert by_ticker["FULL"].confidence == 1.0
    session.close()
