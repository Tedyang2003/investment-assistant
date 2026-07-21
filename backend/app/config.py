from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    database_url: str = "sqlite:///./data/investment_assistant.db"

    data_provider: str = "yfinance"
    ticker_universe: list[str] = [
        "AAPL", "MSFT", "GOOGL", "AMZN", "SPY", "SOFI",
        "NVDA", "META", "TSLA",  # more mega-cap tech + high-beta growth
        "JPM", "JNJ", "XOM", "KO",  # value/dividend staples across financials, healthcare, energy, consumer
        "QQQ",  # growth-tilted ETF, contrasts with SPY's broad market
    ]
    enabled_signal_sources: list[str] = [
        "persona.value",
        "persona.growth",
        "persona.momentum",
        "persona.contrarian",
    ]

    # Market-cap floor applied by NasdaqScreenerProvider when screening for new
    # candidates, and the cap on how many candidates get pushed through the
    # (expensive - one yfinance round-trip each) per-symbol ingest+score pipeline
    # in a single discovery run.
    discovery_min_market_cap: float = 0
    discovery_max_candidates: int = 200

    # How many candidates' data gets fetched from yfinance concurrently during
    # discovery. Network-bound, not CPU-bound, so threads help here despite the
    # GIL. Kept modest to avoid hammering yfinance hard enough to get rate-limited.
    discovery_fetch_workers: int = 8

    cors_origins: list[str] = ["http://localhost:5173"]

    # Configurations for the background scheduling of the 3 jobs
    # Allows for live service updating instead of manual Discovery/Ingest
    # Off by default in monkey patch 
    scheduler_enabled: bool = True
    ingest_interval_minutes: float = 10
    discovery_interval_minutes: float = 4

    # How often and how many at a time, previously discovered but unpromoted
    # candidate refetching and rescoring
    discovery_refresh_interval_minutes: float = 5
    discovery_refresh_batch_size: int = 25





settings = Settings()
