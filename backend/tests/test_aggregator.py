from datetime import datetime

import pytest

from app.config import settings
from app.scoring import aggregator as aggregator_module
from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.signals.registry import SignalSourceRegistry
from app.storage.repositories import (
    AggregateScoreRepository,
    SignalScoreRepository,
    SignalSourceConfigRepository,
    TickerRepository,
)


class FakeSignalSource(SignalSource):
    """Minimal SignalSource test double - scripts canned per-ticker scores
    (or a failure) without needing a real persona or MarketDataAccess data."""

    def __init__(self, source_id: str, scores_by_ticker: dict[str, float] | None = None, raises: bool = False):
        self._source_id = source_id
        self._scores_by_ticker = scores_by_ticker or {}
        self._raises = raises

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id=self._source_id,
            display_name=self._source_id,
            category="test",
            description="Test double for aggregator tests.",
            version="0.0.1",
        )

    def required_fields(self) -> list[str]:
        return []

    def compute_scores(self, tickers: list[str], data_access) -> list[SignalScore]:
        if self._raises:
            raise RuntimeError(f"simulated failure for {self._source_id}")
        return [
            SignalScore(
                ticker=ticker,
                source_id=self._source_id,
                score=score,
                confidence=1.0,
                rationale={},
                computed_at=datetime.now(),
            )
            for ticker, score in self._scores_by_ticker.items()
            if ticker in tickers
        ]


def _seed_ticker(session_factory, symbol: str) -> None:
    session = session_factory()
    TickerRepository(session).upsert(symbol, name=f"{symbol} Inc.", asset_type="stock")
    session.commit()
    session.close()


def _run(monkeypatch, test_session_factory, registry, enabled_source_ids):
    """Points run_aggregation at the in-memory test session and a fixed set of
    enabled sources before invoking it, mirroring tests/test_ingest.py's _run helper."""
    monkeypatch.setattr(aggregator_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "enabled_signal_sources", enabled_source_ids)
    aggregator_module.run_aggregation(registry)


def test_weighted_average_uses_source_config_weight(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    setup_session = test_session_factory()
    SignalSourceConfigRepository(setup_session).get_or_create("fake.a", default_weight=3.0)
    SignalSourceConfigRepository(setup_session).get_or_create("fake.b", default_weight=1.0)
    setup_session.commit()
    setup_session.close()

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.a", {"AAPL": 1.0}))
    registry.register(FakeSignalSource("fake.b", {"AAPL": -1.0}))

    _run(monkeypatch, test_session_factory, registry, ["fake.a", "fake.b"])

    session = test_session_factory()
    row = AggregateScoreRepository(session).list_board()[0]
    # (1.0*3 + -1.0*1) / (3+1) = 0.5
    assert row.aggregate_score == pytest.approx(0.5)
    assert row.source_count == 2
    session.close()


def test_disagreement_is_spread_between_max_and_min_contributing_scores(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.bull", {"AAPL": 0.8}))
    registry.register(FakeSignalSource("fake.bear", {"AAPL": -0.6}))

    _run(monkeypatch, test_session_factory, registry, ["fake.bull", "fake.bear"])

    session = test_session_factory()
    row = AggregateScoreRepository(session).list_board()[0]
    assert row.disagreement == pytest.approx(1.4)
    session.close()


def test_single_contributing_source_leaves_disagreement_none(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.solo", {"AAPL": 0.5}))

    _run(monkeypatch, test_session_factory, registry, ["fake.solo"])

    session = test_session_factory()
    row = AggregateScoreRepository(session).list_board()[0]
    assert row.source_count == 1
    assert row.disagreement is None
    session.close()


def test_one_source_failing_does_not_block_others(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.broken", raises=True))
    registry.register(FakeSignalSource("fake.ok", {"AAPL": 0.5}))

    _run(monkeypatch, test_session_factory, registry, ["fake.broken", "fake.ok"])

    session = test_session_factory()
    row = AggregateScoreRepository(session).list_board()[0]
    assert row.source_count == 1
    assert row.aggregate_score == pytest.approx(0.5)
    session.close()


def test_source_not_in_enabled_signal_sources_list_is_skipped(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.excluded", {"AAPL": 0.9}))

    _run(monkeypatch, test_session_factory, registry, [])  # not enabled at the env/settings layer

    session = test_session_factory()
    assert SignalScoreRepository(session).get_for_ticker("AAPL") == []
    assert AggregateScoreRepository(session).list_board() == []
    session.close()


def test_source_disabled_via_signal_source_config_is_skipped(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    setup_session = test_session_factory()
    config = SignalSourceConfigRepository(setup_session).get_or_create("fake.off")
    config.enabled = False
    setup_session.commit()
    setup_session.close()

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.off", {"AAPL": 0.9}))

    _run(monkeypatch, test_session_factory, registry, ["fake.off"])

    session = test_session_factory()
    assert AggregateScoreRepository(session).list_board() == []
    session.close()


def test_signal_scores_are_persisted_for_each_contributing_source(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "AAPL")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.a", {"AAPL": 0.4}))

    _run(monkeypatch, test_session_factory, registry, ["fake.a"])

    session = test_session_factory()
    rows = SignalScoreRepository(session).get_for_ticker("AAPL")
    assert len(rows) == 1
    assert rows[0].source_id == "fake.a"
    assert rows[0].score == 0.4
    session.close()


def test_ticker_with_no_contributing_scores_gets_no_aggregate_row(monkeypatch, test_session_factory):
    _seed_ticker(test_session_factory, "NODATA")

    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource("fake.a", {}))  # never scores NODATA

    _run(monkeypatch, test_session_factory, registry, ["fake.a"])

    session = test_session_factory()
    assert AggregateScoreRepository(session).list_board() == []
    session.close()
