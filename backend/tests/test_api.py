from datetime import date

from fastapi.testclient import TestClient

from app import main as main_module
from app.storage.repositories import (
    AggregateScoreRepository,
    PriceBarRepository,
    SignalScoreRepository,
    TickerRepository,
)


def _client(monkeypatch, test_session_factory):
    monkeypatch.setattr(main_module, "SessionLocal", test_session_factory)
    return TestClient(main_module.app)


def test_health_returns_ok():
    client = TestClient(main_module.app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_list_tickers_returns_board_rows(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock")
    AggregateScoreRepository(session).upsert("AAPL", aggregate_score=0.42, source_count=3, disagreement=0.5)
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/tickers")

    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["symbol"] == "AAPL"
    assert body[0]["aggregate_score"] == 0.42
    assert body[0]["disagreement"] == 0.5


def test_get_ticker_detail_includes_per_source_scores_and_price_history(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock")
    PriceBarRepository(session).upsert(
        "AAPL", bar_date=date(2026, 7, 10), open=1.0, high=2.0, low=1.0, close=1.5, volume=100
    )
    SignalScoreRepository(session).upsert(
        ticker_symbol="AAPL", source_id="persona.value", score=0.7, confidence=0.9, rationale={"pe_ratio": 10.0}
    )
    AggregateScoreRepository(session).upsert("AAPL", aggregate_score=0.7, source_count=1, disagreement=None)
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/tickers/AAPL")

    assert resp.status_code == 200
    body = resp.json()
    assert body["symbol"] == "AAPL"
    assert body["scores"][0]["source_id"] == "persona.value"
    assert body["scores"][0]["display_name"] == "Value"
    assert body["scores"][0]["rationale"] == {"pe_ratio": 10.0}
    assert len(body["price_history"]) == 1
    assert body["price_history"][0]["close"] == 1.5


def test_get_ticker_detail_404_for_unknown_symbol(monkeypatch, test_session_factory):
    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/tickers/NOPE")
    assert resp.status_code == 404


def test_get_ticker_detail_handles_ticker_with_no_aggregate_yet(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("FRESH", name="Fresh Corp.", asset_type="stock")
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/tickers/FRESH")

    assert resp.status_code == 200
    body = resp.json()
    assert body["aggregate_score"] is None
    assert body["source_count"] == 0
    assert body["disagreement"] is None
    assert body["scores"] == []


def test_list_signal_sources_returns_all_four_personas(monkeypatch, test_session_factory):
    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/signal-sources")

    assert resp.status_code == 200
    ids = {source["source_id"] for source in resp.json()}
    assert ids == {"persona.value", "persona.growth", "persona.momentum", "persona.contrarian"}


def test_trigger_ingest_calls_run_ingestion(monkeypatch):
    called = {}
    monkeypatch.setattr(main_module, "run_ingestion", lambda: called.setdefault("ran", True))

    client = TestClient(main_module.app)
    resp = client.post("/api/ingest")

    assert resp.status_code == 200
    assert called.get("ran") is True


def test_trigger_recompute_calls_run_aggregation(monkeypatch):
    called = {}
    monkeypatch.setattr(main_module, "run_aggregation", lambda: called.setdefault("ran", True))

    client = TestClient(main_module.app)
    resp = client.post("/api/scores/recompute")

    assert resp.status_code == 200
    assert called.get("ran") is True
