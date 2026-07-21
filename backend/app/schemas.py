from datetime import date, datetime

from pydantic import BaseModel


class SignalScoreOut(BaseModel):
    source_id: str
    display_name: str
    score: float
    confidence: float | None
    rationale: dict
    computed_at: datetime
    stale: bool


class PriceBarOut(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class TickerBoardRow(BaseModel):
    symbol: str
    name: str
    asset_type: str
    exchange: str | None
    market_cap: float | None
    current_price: float | None
    aggregate_score: float
    source_count: int
    disagreement: float | None
    computed_at: datetime


class TickerDetail(BaseModel):
    symbol: str
    name: str
    asset_type: str
    aggregate_score: float | None
    source_count: int
    disagreement: float | None
    scores: list[SignalScoreOut]
    price_history: list[PriceBarOut]


class DiscoveryRequest(BaseModel):
    min_market_cap: float | None = None
    exchange: str | None = None  # "nasdaq" | "nyse" | "amex" | None (all)
    max_candidates: int | None = None


class DiscoveryCandidateOut(BaseModel):
    symbol: str
    name: str
    asset_type: str
    exchange: str | None
    market_cap: float | None
    current_price: float | None
    aggregate_score: float | None
    source_count: int
    disagreement: float | None
    discovered_at: datetime


class SignalSourceOut(BaseModel):
    source_id: str
    display_name: str
    category: str
    description: str
    version: str
    enabled: bool
    weight: float
