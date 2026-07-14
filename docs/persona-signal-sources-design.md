# Persona Signal Sources — Design Brief

Handoff doc for building the four MVP persona `SignalSource` implementations
(Value, Growth, Momentum, Contrarian). Written to be self-contained — read
this plus the referenced files, no other conversation context required.

## Context

Investment Assistant scores tickers from multiple independent "signal
sources." Each source implements a shared interface, computes its own opinion
of a ticker, and returns a `SignalScore`. A later aggregation step (not part
of this task) combines every source's scores into one `AggregateScore` per
ticker. See `docs/scoring-model.md` for the full pipeline explanation.

This task is **only** the four persona sources — rule-based strategies that
score tickers off fundamentals/price data already sitting in the database.
Aggregation, the registry wiring into a running app, and the API layer are
separate, later phases. Do not build those here.

## The contract you must implement

Read `backend/app/signals/base.py` in full before starting — it's short.
Summary:

```python
@dataclass(frozen=True)
class SignalScore:
    ticker: str
    source_id: str            # e.g. "persona.value"
    score: float               # -1.0 (bearish) .. +1.0 (bullish)
    confidence: float | None   # 0..1, or None if not estimated
    rationale: dict            # raw metrics considered, for UI drill-down/debug
    computed_at: datetime
    stale: bool = False        # leave False - staleness is computed elsewhere later

class SignalSourceMetadata(BaseModel):
    source_id: str
    display_name: str
    category: str              # use "persona" for all four
    description: str
    version: str

class SignalSource(ABC):
    @property
    @abstractmethod
    def metadata(self) -> SignalSourceMetadata: ...
    @abstractmethod
    def required_fields(self) -> list[str]: ...
    @abstractmethod
    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]: ...
```

Each persona is a class implementing this ABC. Do not modify `base.py`,
`app/signals/registry.py`, or `app/storage/market_data_access.py` — they're
already built, tested, and other code depends on their current shape.

## The data you have available

Everything comes through `MarketDataAccess` (`app/storage/market_data_access.py`)
— never touch the ORM/repositories/session directly from a persona.

```python
class MarketDataAccess:
    def get_price_history(self, ticker_symbol: str, limit: int = 365) -> list[PriceBarData]: ...
    def get_latest_fundamentals(self, ticker_symbol: str) -> FundamentalsData | None: ...

@dataclass(frozen=True)
class PriceBarData:
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int

@dataclass(frozen=True)
class FundamentalsData:
    as_of: date
    pe_ratio: float | None
    pb_ratio: float | None
    dividend_yield: float | None
    debt_to_equity: float | None
    revenue_growth_yoy: float | None
    earnings_growth_yoy: float | None
    market_cap: float | None
```

`get_price_history` returns bars newest-first (see `PriceBarRepository.get_history`
— `order_by(date.desc())`), up to `limit` bars, and can return an empty list
if nothing has been ingested for that ticker yet. `get_latest_fundamentals`
returns `None` if no fundamentals snapshot exists.

**Known data quirk:** `dividend_yield` comes from yfinance already as a
percentage-like number (e.g. `0.34` means 0.34%), while `revenue_growth_yoy`
and `earnings_growth_yoy` are fractions (e.g. `0.166` means 16.6%). These are
NOT on the same scale. If the Value persona uses `dividend_yield`, do not
directly compare/combine it with the growth fields without accounting for
this — treat it as its own independent signal.

Any individual field on `FundamentalsData` can be `None` (a real ticker may
be missing PE ratio, debt/equity, etc.). Handle this explicitly per persona
(see "Missing data handling" below) — do not assume fields are populated.

## Missing data handling (required, do not skip)

This is the most important behavioral rule. A persona must never raise or
crash because data is missing for one ticker — it must skip that ticker and
keep going for the rest. `compute_scores` is allowed, and expected, to return
fewer `SignalScore`s than tickers requested when data is insufficient. This
mirrors `app/jobs/ingest.py`'s per-ticker failure isolation and is already
proven at the framework level in `tests/test_signals.py::test_source_can_return_fewer_scores_than_tickers_requested`.

Concretely: for each ticker, if the fields this persona needs are `None` or
price history is too short to compute its indicator, skip that ticker (don't
add it to the result list) rather than raising or fabricating a score.

`required_fields()` should return the field names this persona reads (e.g.
`["pe_ratio", "pb_ratio"]` for Value) — documentation of the dependency, used
later for UI/debugging, not currently machine-enforced.

## Score/confidence/rationale conventions

- `score`: normalize to **-1.0..+1.0**. Pick clear, documented thresholds
  rather than arbitrary continuous formulas where possible — this is a
  personal decision-support tool, and a human-readable rule ("PE below 15 →
  positive") is more valuable than an opaque continuous score. A blend of
  "threshold gives direction, magnitude of deviation gives strength" is fine.
- `confidence`: 0..1, reflecting how much data backed the score (e.g. fewer
  available metrics → lower confidence). `None` is acceptable if a persona
  doesn't want to estimate this yet — don't overthink it for MVP.
- `rationale`: a plain dict of the actual metric values considered and the
  thresholds used, e.g. `{"pe_ratio": 12.3, "pe_threshold": 15.0, "pb_ratio": 1.8}`.
  Must be JSON-serializable (it's stored in a JSON DB column) — floats, ints,
  strings, bools, nested dicts/lists only. No dataclasses/datetimes inside it.
- `computed_at`: `datetime.now()` at the time of scoring.
- `stale`: leave `False`. Not this task's concern.

## Suggested starting rules per persona

These are a concrete starting spec, not gospel — reasonable judgment calls
are fine, but keep them rule-based and explainable (no opaque ML). Document
whatever thresholds you land on in each persona's `SignalSourceMetadata.description`.

**`persona.value`** (`app/signals/personas/value.py`, class `ValuePersona`)
Cheap relative to fundamentals = bullish. Use `pe_ratio` and `pb_ratio` from
`FundamentalsData` as the primary signals (lower = more bullish, e.g. PE < 15
and PB < 3 as a starting bullish threshold). `debt_to_equity` can temper the
score (high leverage reduces confidence/score even if cheap). Skip a ticker
if both `pe_ratio` and `pb_ratio` are `None`.

**`persona.growth`** (`app/signals/personas/growth.py`, class `GrowthPersona`)
Strong growth = bullish. Use `revenue_growth_yoy` and `earnings_growth_yoy`
(both are fractions, e.g. 0.15 = 15%). Skip a ticker if both are `None`.

**`persona.momentum`** (`app/signals/personas/momentum.py`, class `MomentumPersona`)
Recent uptrend = bullish. Uses `get_price_history`, not fundamentals — e.g.
compare recent close price against a moving average over a window (pick
something like 20 or 50 bars), or simple % change over a lookback window.
Skip a ticker if it has fewer price bars than your window needs.

**`persona.contrarian`** (`app/signals/personas/contrarian.py`, class `ContrarianPersona`)
Bets against the crowd — the opposite lens from momentum. A reasonable
starting rule: score a sharp recent price decline as bullish ("buy the dip",
assumes overreaction/reversion) and an extreme recent rally as bearish
("overextended"). Also uses `get_price_history`. Make sure this is genuinely
a different signal from momentum, not just its negation of the same formula
with no independent reasoning — document why the threshold you pick
represents "overreaction" specifically.

## File layout

```
backend/app/signals/personas/
    __init__.py          # exposes register_personas(registry) -> None,
                          # which instantiates all four and calls
                          # registry.register() for each. Do NOT wire this
                          # into an app entrypoint yet - no such entrypoint
                          # exists yet (later phase). Just provide the
                          # function.
    value.py              # ValuePersona
    growth.py              # GrowthPersona
    momentum.py            # MomentumPersona
    contrarian.py           # ContrarianPersona
```

Each persona's `source_id` must exactly match the strings already declared in
`backend/app/config.py`'s `Settings.enabled_signal_sources` default:
`"persona.value"`, `"persona.growth"`, `"persona.momentum"`, `"persona.contrarian"`.

## Testing pattern (required — follow existing conventions, don't invent new ones)

Look at `backend/tests/conftest.py` (`test_session_factory` fixture — in-memory
SQLite, shared across connections via `StaticPool`) and
`backend/tests/test_ingest.py` for the established pattern. Do the same here:

1. Use the `test_session_factory` fixture to get a real session against an
   in-memory DB.
2. Seed `PriceBar`/`FundamentalsSnapshot`/`Ticker` rows directly via the
   repositories (`app/storage/repositories.py`) — this is fixture data you
   control, not real network calls.
3. Construct a real `MarketDataAccess(session)` (don't mock it).
4. Instantiate the persona and call `compute_scores([...], data_access)`.
5. Assert on the returned `SignalScore`s — score sign/magnitude for known
   fixture inputs (e.g. "PE of 8 with threshold 15 should score positive"),
   and that a ticker with missing required data is correctly skipped
   (returns fewer scores than tickers requested — same shape as
   `tests/test_signals.py`'s existing test for this).

One test file per persona is fine (`tests/test_persona_value.py`, etc.), or
group them — match whatever's more readable. Every persona needs at minimum:
a clear-bullish-case test, a clear-bearish-case test, and a missing-data
test.

## Explicit non-goals for this task

- No changes to `app/signals/base.py`, `app/signals/registry.py`,
  `app/storage/market_data_access.py`, or anything in `app/storage/`.
- No aggregation logic (combining multiple sources' scores into one) — that's
  the next phase.
- No wiring into a FastAPI app or job entrypoint — `app/main.py` doesn't
  exist yet.
- No new database migrations — no schema changes are needed for this task.

## Definition of done

- Four persona classes, each implementing `SignalSource` correctly, in
  `app/signals/personas/`.
- `register_personas(registry)` helper that registers all four.
- Tests for all four (bullish, bearish, missing-data cases minimum) passing
  alongside the existing suite: `python -m pytest` from `backend/` should
  show the existing 10 tests plus all new ones green.
