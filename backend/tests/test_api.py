from datetime import date

from fastapi.testclient import TestClient

from app import main as main_module
from app.config import settings
from app.storage.repositories import (
    AggregateScoreRepository,
    FundamentalsSnapshotRepository,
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


def test_list_tickers_excludes_inactive_tickers(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock", is_active=True)
    TickerRepository(session).upsert(
        "CAND", name="Candidate Co.", asset_type="stock", origin="discovered", is_active=False
    )
    AggregateScoreRepository(session).upsert("AAPL", aggregate_score=0.1, source_count=1)
    AggregateScoreRepository(session).upsert("CAND", aggregate_score=0.9, source_count=1)  # scored but not promoted
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/tickers")

    assert resp.status_code == 200
    assert [row["symbol"] for row in resp.json()] == ["AAPL"]


def test_trigger_discovery_with_no_body_uses_settings_defaults(monkeypatch):
    captured = {}
    monkeypatch.setattr(main_module, "run_discovery", lambda criteria: captured.setdefault("criteria", criteria))
    monkeypatch.setattr(settings, "discovery_min_market_cap", 2_000_000_000)
    monkeypatch.setattr(settings, "discovery_max_candidates", 25)

    client = TestClient(main_module.app)
    resp = client.post("/api/discovery")

    assert resp.status_code == 200
    criteria = captured["criteria"]
    assert criteria.min_market_cap == 2_000_000_000
    assert criteria.max_candidates == 25
    assert criteria.exchange is None


def test_trigger_discovery_with_body_overrides_settings(monkeypatch):
    captured = {}
    monkeypatch.setattr(main_module, "run_discovery", lambda criteria: captured.setdefault("criteria", criteria))

    client = TestClient(main_module.app)
    resp = client.post(
        "/api/discovery", json={"min_market_cap": 500_000_000, "exchange": "nyse", "max_candidates": 10}
    )

    assert resp.status_code == 200
    criteria = captured["criteria"]
    assert criteria.min_market_cap == 500_000_000
    assert criteria.exchange == "nyse"
    assert criteria.max_candidates == 10


def test_trigger_discovery_with_partial_body_fills_in_settings_defaults(monkeypatch):
    captured = {}
    monkeypatch.setattr(main_module, "run_discovery", lambda criteria: captured.setdefault("criteria", criteria))
    monkeypatch.setattr(settings, "discovery_max_candidates", 25)

    client = TestClient(main_module.app)
    resp = client.post("/api/discovery", json={"exchange": "amex"})

    assert resp.status_code == 200
    criteria = captured["criteria"]
    assert criteria.exchange == "amex"
    assert criteria.max_candidates == 25


def test_list_discovery_candidates_ranked_by_score_excludes_tracked(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("TRACKED", name="Tracked Co.", asset_type="stock", is_active=True)
    TickerRepository(session).upsert(
        "LOWSCORE", name="Low Score Co.", asset_type="stock", origin="discovered", is_active=False
    )
    TickerRepository(session).upsert(
        "HIGHSCORE", name="High Score Co.", asset_type="stock", origin="discovered", is_active=False
    )
    AggregateScoreRepository(session).upsert("TRACKED", aggregate_score=0.99, source_count=1)
    AggregateScoreRepository(session).upsert("LOWSCORE", aggregate_score=0.1, source_count=1)
    AggregateScoreRepository(session).upsert("HIGHSCORE", aggregate_score=0.8, source_count=1)
    FundamentalsSnapshotRepository(session).upsert("HIGHSCORE", as_of=date(2026, 7, 13), market_cap=5_000_000_000.0)
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.get("/api/discovery/candidates")

    assert resp.status_code == 200
    body = resp.json()
    assert [row["symbol"] for row in body] == ["HIGHSCORE", "LOWSCORE"]  # TRACKED excluded, ranked by score
    assert body[0]["market_cap"] == 5_000_000_000.0


def test_list_discovery_candidates_min_market_cap_filters_live_without_rescan(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert(
        "SMALLCAP", name="Small Cap Co.", asset_type="stock", origin="discovered", is_active=False
    )
    TickerRepository(session).upsert(
        "BIGCAP", name="Big Cap Co.", asset_type="stock", origin="discovered", is_active=False
    )
    TickerRepository(session).upsert(
        "UNKNOWNCAP", name="Unknown Cap Co.", asset_type="stock", origin="discovered", is_active=False
    )
    AggregateScoreRepository(session).upsert("SMALLCAP", aggregate_score=0.1, source_count=1)
    AggregateScoreRepository(session).upsert("BIGCAP", aggregate_score=0.2, source_count=1)
    AggregateScoreRepository(session).upsert("UNKNOWNCAP", aggregate_score=0.3, source_count=1)
    FundamentalsSnapshotRepository(session).upsert("SMALLCAP", as_of=date(2026, 7, 13), market_cap=500_000_000.0)
    FundamentalsSnapshotRepository(session).upsert("BIGCAP", as_of=date(2026, 7, 13), market_cap=5_000_000_000.0)
    # UNKNOWNCAP has no fundamentals snapshot at all - market_cap unknown.
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)

    resp = client.get("/api/discovery/candidates")
    assert {row["symbol"] for row in resp.json()} == {"SMALLCAP", "BIGCAP", "UNKNOWNCAP"}

    resp = client.get("/api/discovery/candidates", params={"min_market_cap": 1_000_000_000})
    assert [row["symbol"] for row in resp.json()] == ["BIGCAP"]  # SMALLCAP and unknown-cap filtered out


def test_promote_moves_candidate_onto_board(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert(
        "CAND", name="Candidate Co.", asset_type="stock", origin="discovered", is_active=False
    )
    session.commit()
    session.close()

    monkeypatch.setattr(main_module, "ingest_symbol", lambda *args, **kwargs: True)
    monkeypatch.setattr(main_module, "score_symbols", lambda *args, **kwargs: None)

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/CAND/promote")

    assert resp.status_code == 200
    session = test_session_factory()
    assert TickerRepository(session).get("CAND").is_active is True
    session.close()


def test_promote_succeeds_even_if_immediate_refresh_fails(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert(
        "CAND", name="Candidate Co.", asset_type="stock", origin="discovered", is_active=False
    )
    session.commit()
    session.close()

    def _raise(*args, **kwargs):
        raise RuntimeError("simulated network failure")

    monkeypatch.setattr(main_module, "ingest_symbol", _raise)

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/CAND/promote")

    # The promotion itself must still succeed - only the best-effort refresh failed.
    assert resp.status_code == 200
    session = test_session_factory()
    assert TickerRepository(session).get("CAND").is_active is True
    session.close()


def test_promote_unknown_symbol_404(monkeypatch, test_session_factory):
    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/NOPE/promote")
    assert resp.status_code == 404


def test_promote_non_candidate_ticker_400(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock", origin="configured")
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/AAPL/promote")
    assert resp.status_code == 400


def test_promote_already_active_discovered_ticker_400(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert(
        "CAND", name="Candidate Co.", asset_type="stock", origin="discovered", is_active=True
    )
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/CAND/promote")
    assert resp.status_code == 400


def test_untrack_removes_ticker_from_board(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock", is_active=True)
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/AAPL/untrack")

    assert resp.status_code == 200
    session = test_session_factory()
    assert TickerRepository(session).get("AAPL").is_active is False
    session.close()


def test_untrack_unknown_symbol_404(monkeypatch, test_session_factory):
    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/NOPE/untrack")
    assert resp.status_code == 404


def test_untrack_already_inactive_400(monkeypatch, test_session_factory):
    session = test_session_factory()
    TickerRepository(session).upsert("AAPL", name="Apple Inc.", asset_type="stock", is_active=False)
    session.commit()
    session.close()

    client = _client(monkeypatch, test_session_factory)
    resp = client.post("/api/tickers/AAPL/untrack")
    assert resp.status_code == 400
