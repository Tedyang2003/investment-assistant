from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel

from app.storage.market_data_access import MarketDataAccess


# One source's opinion on one ticker. Frozen (immutable) - a score is a fact
# about a point in time, not something callers should mutate after the fact.
@dataclass(frozen=True)
class SignalScore:
    ticker: str
    source_id: str  # e.g. "persona.value"
    score: float  # normalized -1.0 (bearish) .. +1.0 (bullish)
    confidence: float | None  # 0..1, None if the source doesn't estimate confidence
    rationale: dict
    computed_at: datetime
    stale: bool = False


# Describes a signal source itself (not its output) - what the registry and
# UI use to list/label sources without needing to run them.
class SignalSourceMetadata(BaseModel):
    source_id: str
    display_name: str
    category: str  # "persona" | "insider_activity" | "analyst_consensus" | ...
    description: str
    version: str


# Interface every signal source must implement. The registry, aggregator, and
# API only ever depend on this - never on a concrete source - so new sources
# (personas now, filing-trackers/analyst-consensus later) are peers that plug
# in with zero changes to the rest of the pipeline.
class SignalSource(ABC):
    @property
    @abstractmethod
    def metadata(self) -> SignalSourceMetadata: ...

    @abstractmethod
    def required_fields(self) -> list[str]: ...

    @abstractmethod
    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]: ...
