from pydantic_settings import BaseSettings, SettingsConfigDict

# Use of Pydantic Settings Class
class Settings(BaseSettings):
    # Standard Pydantic Settings
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # Custom Settings
    database_url: str = "sqlite:///./data/investment_assistant.db"
    
    # Finance Data Settings
    data_provider: str = "yfinance"
    ticker_universe: list[str] = ["AAPL", "MSFT", "GOOGL", "AMZN", "SPY"]
    enabled_signal_sources: list[str] = [
        "persona.value",
        "persona.growth",
        "persona.momentum",
        "persona.contrarian",
    ]

    # CORS Settings
    cors_origins: list[str] = ["http://localhost:5173"]

# Export the Settings Class
settings = Settings()