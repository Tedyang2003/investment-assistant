from datetime import datetime

import pytest

from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.signals.registry import SignalSourceRegistry
from app.storage.market_data_access import MarketDataAccess

#  Fake source generator 
class FakeSignalSource(SignalSource):
    """Minimal SignalSource test double - not a real strategy, just enough to
    prove the registry/interface mechanics work before real personas exist."""

    def __init__(self, source_id: str = "fake.source", scores_by_ticker: dict[str, float] | None = None):
        self._source_id = source_id
        self._scores_by_ticker = scores_by_ticker or {}

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id=self._source_id,
            display_name="Fake Source",
            category="test",
            description="Test double for registry/framework tests.",
            version="0.0.1",
        )

    def required_fields(self) -> list[str]:
        return []

    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]:
        # Only returns a score for tickers it has data for - proves a source
        # can return fewer scores than tickers requested (missing-data case).
        return [
            SignalScore(
                ticker=ticker,
                source_id=self._source_id,
                score=self._scores_by_ticker[ticker],
                confidence=1.0,
                rationale={},
                computed_at=datetime.now(),
            )
            for ticker in tickers
            if ticker in self._scores_by_ticker
        ]

# Test source registration
def test_register_then_get_returns_the_same_source():
    registry = SignalSourceRegistry()
    source = FakeSignalSource()

    registry.register(source)

    assert registry.get("fake.source") is source

# Test retrieval of unknown source
def test_get_unknown_source_id_returns_none():
    registry = SignalSourceRegistry()

    assert registry.get("does.not.exist") is None

#  Test Duplicated source registration
def test_registering_duplicate_source_id_raises():
    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource(source_id="fake.source"))

    with pytest.raises(ValueError):
        registry.register(FakeSignalSource(source_id="fake.source"))

#  Test multi source registration
def test_list_all_returns_every_registered_source():
    registry = SignalSourceRegistry()
    registry.register(FakeSignalSource(source_id="fake.one"))
    registry.register(FakeSignalSource(source_id="fake.two"))

    ids = {source.metadata.source_id for source in registry.list_all()}

    assert ids == {"fake.one", "fake.two"}

# Test source return where ticker > source due to lack of ticker data 
def test_source_can_return_fewer_scores_than_tickers_requested():
    source = FakeSignalSource(source_id="fake.source", scores_by_ticker={"AAPL": 0.5})

    scores = source.compute_scores(["AAPL", "MSFT"], data_access=None)

    assert len(scores) == 1
    assert scores[0].ticker == "AAPL"
    assert scores[0].score == 0.5
