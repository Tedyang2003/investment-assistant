from datetime import date, datetime

from app.config import settings
from app.discovery.provider import DiscoveredTickerCandidate, DiscoveryCriteria, DiscoveryProvider
from app.ingestion.provider import DataProvider, ProviderFundamentals, ProviderPriceBar, ProviderTickerMetadata
from app.jobs import discover as discover_module
from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.signals.registry import SignalSourceRegistry
from app.storage.repositories import AggregateScoreRepository, PriceBarRepository, TickerRepository

_BAR = ProviderPriceBar(date=date(2026, 7, 13), open=100.0, high=101.0, low=99.0, close=100.5, volume=1000)


class FakeDataProvider(DataProvider):
    """Test double standing in for yfinance - lets each test script canned
    responses (or a failure) per ticker without hitting the network."""

    def __init__(self, metadata=None, price_history=None, fundamentals=None, raise_for=()):
        self._metadata = metadata or {}
        self._price_history = price_history or {}
        self._fundamentals = fundamentals or {}
        self._raise_for = set(raise_for)

    def get_ticker_metadata(self, ticker_symbol: str) -> ProviderTickerMetadata | None:
        if ticker_symbol in self._raise_for:
            raise RuntimeError(f"simulated failure for {ticker_symbol}")
        return self._metadata.get(ticker_symbol)

    def get_price_history(self, ticker_symbol: str, lookback_days: int = 365) -> list[ProviderPriceBar]:
        return self._price_history.get(ticker_symbol, [])

    def get_fundamentals(self, ticker_symbol: str) -> ProviderFundamentals | None:
        return self._fundamentals.get(ticker_symbol)


class FakeDiscoveryProvider(DiscoveryProvider):
    """Test double standing in for NasdaqScreenerProvider - returns a fixed
    candidate list regardless of criteria."""

    def __init__(self, candidates: list[DiscoveredTickerCandidate]):
        self._candidates = candidates

    def find_candidates(self, criteria: DiscoveryCriteria) -> list[DiscoveredTickerCandidate]:
        return self._candidates


class FakeSignalSource(SignalSource):
    """Minimal SignalSource test double - scripts a canned score for whichever
    tickers it's asked about, so scoring doesn't depend on real persona logic."""

    def __init__(self, source_id: str = "fake.source", score: float = 0.5):
        self._source_id = source_id
        self._score = score

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id=self._source_id, display_name=self._source_id, category="test", description="", version="0.0.1"
        )

    def required_fields(self) -> list[str]:
        return []

    def compute_scores(self, tickers: list[str], data_access) -> list[SignalScore]:
        return [
            SignalScore(
                ticker=ticker, source_id=self._source_id, score=self._score, confidence=1.0, rationale={},
                computed_at=datetime.now(),
            )
            for ticker in tickers
        ]


def _candidate(symbol: str, market_cap: float = 5_000_000_000.0) -> DiscoveredTickerCandidate:
    return DiscoveredTickerCandidate(symbol=symbol, name=f"{symbol} Inc.", sector="Technology", market_cap=market_cap, country="United States")


def _registry() -> SignalSourceRegistry:
    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource())
    return registry


def _run(monkeypatch, test_session_factory, discovery_provider, data_provider, registry=None):
    monkeypatch.setattr(discover_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "enabled_signal_sources", ["fake.source"])
    discover_module.run_discovery(discovery_provider, data_provider, registry or _registry())


def test_new_candidate_is_ingested_and_scored(monkeypatch, test_session_factory):
    discovery_provider = FakeDiscoveryProvider([_candidate("NEWCO")])
    data_provider = FakeDataProvider(
        metadata={"NEWCO": ProviderTickerMetadata(name="New Co.", asset_type="stock", exchange="NMS")},
        price_history={"NEWCO": [_BAR]},
    )

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    ticker = TickerRepository(session).get("NEWCO")
    assert ticker is not None
    assert ticker.origin == "discovered" and ticker.is_active is False

    assert len(PriceBarRepository(session).get_history("NEWCO")) == 1

    aggregate = AggregateScoreRepository(session).get("NEWCO")
    assert aggregate is not None and aggregate.aggregate_score == 0.5
    session.close()


def test_already_active_ticker_is_not_touched(monkeypatch, test_session_factory):
    setup_session = test_session_factory()
    TickerRepository(setup_session).upsert(
        symbol="TRACKED", name="Original Name", asset_type="stock", origin="configured", is_active=True
    )
    setup_session.commit()
    setup_session.close()

    discovery_provider = FakeDiscoveryProvider([_candidate("TRACKED")])
    data_provider = FakeDataProvider(
        metadata={"TRACKED": ProviderTickerMetadata(name="Renamed By Discovery", asset_type="stock", exchange="NMS")},
        price_history={"TRACKED": [_BAR]},
    )

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    ticker = TickerRepository(session).get("TRACKED")
    assert ticker.name == "Original Name"  # discovery never touched it
    assert AggregateScoreRepository(session).get("TRACKED") is None  # not scored by discovery either
    session.close()


def test_untracked_configured_ticker_is_not_touched(monkeypatch, test_session_factory):
    setup_session = test_session_factory()
    TickerRepository(setup_session).upsert(
        symbol="RETIRED", name="Retired Co.", asset_type="stock", origin="configured", is_active=False
    )
    setup_session.commit()
    setup_session.close()

    discovery_provider = FakeDiscoveryProvider([_candidate("RETIRED")])
    data_provider = FakeDataProvider(
        metadata={"RETIRED": ProviderTickerMetadata(name="Should Not Apply", asset_type="stock", exchange="NMS")},
        price_history={"RETIRED": [_BAR]},
    )

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    ticker = TickerRepository(session).get("RETIRED")
    assert ticker.name == "Retired Co." and ticker.is_active is False
    assert AggregateScoreRepository(session).get("RETIRED") is None
    session.close()


def test_existing_pending_candidate_is_not_touched_again(monkeypatch, test_session_factory):
    """Once a candidate is known (pending, not yet promoted), discovery leaves it
    alone even if it reappears in a later scan - discovery only ever adds new symbols."""
    setup_session = test_session_factory()
    TickerRepository(setup_session).upsert(
        symbol="CAND", name="Stale Name", asset_type="stock", origin="discovered", is_active=False
    )
    setup_session.commit()
    setup_session.close()

    discovery_provider = FakeDiscoveryProvider([_candidate("CAND")])
    data_provider = FakeDataProvider(
        metadata={"CAND": ProviderTickerMetadata(name="Should Not Apply", asset_type="stock", exchange="NMS")},
        price_history={"CAND": [_BAR]},
    )

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    ticker = TickerRepository(session).get("CAND")
    assert ticker.name == "Stale Name"  # untouched
    assert AggregateScoreRepository(session).get("CAND") is None  # never scored by this run
    session.close()


def test_second_run_discovers_past_first_runs_candidates(monkeypatch, test_session_factory):
    """The max_candidates cap applies to NEW symbols only, applied after filtering
    out already-known ones - otherwise a repeat run with the same screen results
    would re-spend its whole budget on names it already found and never progress."""
    discovery_provider = FakeDiscoveryProvider([_candidate("FIRST"), _candidate("SECOND")])
    data_provider = FakeDataProvider(
        metadata={
            "FIRST": ProviderTickerMetadata(name="First Co.", asset_type="stock", exchange="NMS"),
            "SECOND": ProviderTickerMetadata(name="Second Co.", asset_type="stock", exchange="NMS"),
        },
        price_history={"FIRST": [_BAR], "SECOND": [_BAR]},
    )
    criteria = DiscoveryCriteria(max_candidates=1)

    monkeypatch.setattr(discover_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "enabled_signal_sources", ["fake.source"])

    discover_module.run_discovery(discovery_provider, data_provider, _registry(), criteria)
    session = test_session_factory()
    assert TickerRepository(session).get("FIRST") is not None
    assert TickerRepository(session).get("SECOND") is None
    session.close()

    # Same screener results again, same cap of 1 - should reach SECOND this time,
    # not waste the budget re-confirming FIRST is already known.
    discover_module.run_discovery(discovery_provider, data_provider, _registry(), criteria)
    session = test_session_factory()
    assert TickerRepository(session).get("SECOND") is not None
    session.close()


def test_one_bad_candidate_does_not_block_others(monkeypatch, test_session_factory):
    discovery_provider = FakeDiscoveryProvider([_candidate("GOOD"), _candidate("BAD")])
    data_provider = FakeDataProvider(
        metadata={"GOOD": ProviderTickerMetadata(name="Good Co.", asset_type="stock", exchange="NMS")},
        price_history={"GOOD": [_BAR]},
        raise_for=["BAD"],
    )

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    assert TickerRepository(session).get("GOOD") is not None
    assert TickerRepository(session).get("BAD") is None
    assert AggregateScoreRepository(session).get("GOOD") is not None
    session.close()


def test_candidate_with_no_metadata_is_skipped(monkeypatch, test_session_factory):
    discovery_provider = FakeDiscoveryProvider([_candidate("DELISTED")])
    data_provider = FakeDataProvider(metadata={"DELISTED": None})

    _run(monkeypatch, test_session_factory, discovery_provider, data_provider)

    session = test_session_factory()
    assert TickerRepository(session).get("DELISTED") is None
    assert AggregateScoreRepository(session).list_board() == []
    session.close()
