from datetime import date

from app.config import settings
from app.ingestion.provider import DataProvider, ProviderFundamentals, ProviderPriceBar, ProviderTickerMetadata
from app.jobs import ingest as ingest_module
from app.storage.repositories import FundamentalsSnapshotRepository, PriceBarRepository, TickerRepository

_BAR = ProviderPriceBar(date=date(2026, 7, 13), open=100.0, high=101.0, low=99.0, close=100.5, volume=1000)
_FUNDAMENTALS = ProviderFundamentals(
    as_of=date(2026, 7, 13),
    pe_ratio=20.0,
    pb_ratio=5.0,
    dividend_yield=0.01,
    debt_to_equity=1.5,
    revenue_growth_yoy=0.1,
    earnings_growth_yoy=0.1,
    market_cap=1_000_000_000.0,
)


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


def _run(monkeypatch, test_session_factory, provider, universe):
    """Points run_ingestion at the in-memory test session and a fixed ticker
    universe before invoking it."""
    monkeypatch.setattr(ingest_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "ticker_universe", universe)
    ingest_module.run_ingestion(provider)


def test_happy_path_ingests_metadata_price_and_fundamentals(monkeypatch, test_session_factory):
    provider = FakeDataProvider(
        metadata={"AAPL": ProviderTickerMetadata(name="Apple Inc.", asset_type="stock", exchange="NMS")},
        price_history={"AAPL": [_BAR]},
        fundamentals={"AAPL": _FUNDAMENTALS},
    )

    _run(monkeypatch, test_session_factory, provider, ["AAPL"])

    session = test_session_factory()
    ticker = TickerRepository(session).get("AAPL")
    assert ticker is not None
    assert ticker.name == "Apple Inc." and ticker.is_active is True

    bars = PriceBarRepository(session).get_history("AAPL")
    assert len(bars) == 1 and bars[0].close == 100.5

    snapshot = FundamentalsSnapshotRepository(session).get_latest("AAPL")
    assert snapshot is not None and snapshot.pe_ratio == 20.0
    session.close()


def test_one_ticker_failing_does_not_block_others(monkeypatch, test_session_factory):
    provider = FakeDataProvider(
        metadata={
            "AAPL": ProviderTickerMetadata(name="Apple Inc.", asset_type="stock", exchange="NMS"),
            "MSFT": ProviderTickerMetadata(name="Microsoft Corp.", asset_type="stock", exchange="NMS"),
        },
        price_history={"AAPL": [_BAR], "MSFT": [_BAR]},
        raise_for=["MSFT"],
    )

    _run(monkeypatch, test_session_factory, provider, ["AAPL", "MSFT"])

    session = test_session_factory()
    assert TickerRepository(session).get("AAPL") is not None
    assert TickerRepository(session).get("MSFT") is None
    session.close()


def test_missing_ticker_metadata_skips_ticker_entirely(monkeypatch, test_session_factory):
    provider = FakeDataProvider(metadata={"DELISTED": None})

    _run(monkeypatch, test_session_factory, provider, ["DELISTED"])

    session = test_session_factory()
    assert TickerRepository(session).get("DELISTED") is None
    session.close()


def test_missing_fundamentals_still_ingests_price_history(monkeypatch, test_session_factory):
    provider = FakeDataProvider(
        metadata={"AAPL": ProviderTickerMetadata(name="Apple Inc.", asset_type="stock", exchange="NMS")},
        price_history={"AAPL": [_BAR]},
        fundamentals={"AAPL": None},
    )

    _run(monkeypatch, test_session_factory, provider, ["AAPL"])

    session = test_session_factory()
    assert len(PriceBarRepository(session).get_history("AAPL")) == 1
    assert FundamentalsSnapshotRepository(session).get_latest("AAPL") is None
    session.close()


def test_ticker_removed_from_env_after_seeding_stays_tracked(monkeypatch, test_session_factory):
    """settings.ticker_universe is a one-time seed - once a ticker is known, dropping
    it from .env has no effect. Untracking is an explicit action (see untrack())."""
    monkeypatch.setattr(ingest_module, "SessionLocal", test_session_factory)

    seed_provider = FakeDataProvider(
        metadata={"OLD": ProviderTickerMetadata(name="Old Corp.", asset_type="stock", exchange="NMS")},
        price_history={"OLD": [_BAR]},
    )
    monkeypatch.setattr(settings, "ticker_universe", ["OLD"])
    ingest_module.run_ingestion(seed_provider)

    new_provider = FakeDataProvider(
        metadata={
            "OLD": ProviderTickerMetadata(name="Old Corp.", asset_type="stock", exchange="NMS"),
            "NEW": ProviderTickerMetadata(name="New Corp.", asset_type="stock", exchange="NMS"),
        },
        price_history={"OLD": [_BAR], "NEW": [_BAR]},
    )
    monkeypatch.setattr(settings, "ticker_universe", ["NEW"])

    ingest_module.run_ingestion(new_provider)

    session = test_session_factory()
    assert TickerRepository(session).get("OLD").is_active is True
    assert TickerRepository(session).get("NEW").is_active is True
    session.close()


def test_explicitly_untracked_ticker_is_not_reseeded_while_still_in_env(monkeypatch, test_session_factory):
    monkeypatch.setattr(ingest_module, "SessionLocal", test_session_factory)

    provider = FakeDataProvider(
        metadata={"OLD": ProviderTickerMetadata(name="Old Corp.", asset_type="stock", exchange="NMS")},
        price_history={"OLD": [_BAR]},
    )
    monkeypatch.setattr(settings, "ticker_universe", ["OLD"])
    ingest_module.run_ingestion(provider)

    session = test_session_factory()
    TickerRepository(session).untrack("OLD")
    session.commit()
    session.close()

    # OLD is still sitting in settings.ticker_universe, but it's already "known" -
    # seeding only applies to symbols never seen before, so it should stay untracked.
    ingest_module.run_ingestion(provider)

    session = test_session_factory()
    assert TickerRepository(session).get("OLD").is_active is False
    session.close()


def test_promoted_discovered_ticker_gets_refreshed_even_though_never_in_env(monkeypatch, test_session_factory):
    monkeypatch.setattr(ingest_module, "SessionLocal", test_session_factory)
    monkeypatch.setattr(settings, "ticker_universe", [])

    session = test_session_factory()
    TickerRepository(session).upsert(
        symbol="DISC", name="Discovered Co.", asset_type="stock", origin="discovered", is_active=True
    )
    session.commit()
    session.close()

    provider = FakeDataProvider(
        metadata={"DISC": ProviderTickerMetadata(name="Discovered Co.", asset_type="stock", exchange="NMS")},
        price_history={"DISC": [_BAR]},
    )
    ingest_module.run_ingestion(provider)

    session = test_session_factory()
    bars = PriceBarRepository(session).get_history("DISC")
    assert len(bars) == 1 and bars[0].close == 100.5
    session.close()
