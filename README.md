# Investment Assistant

## Running the app

### Backend (FastAPI)

From `backend/`, with the virtualenv activated:

```
python -m uvicorn app.main:app --reload
```

Serves on `http://localhost:8000`.

If you haven't already, copy `.env.example` to `.env` first and adjust values as needed (DB path, ticker universe, CORS origin).

Use `python -m uvicorn ...` rather than the bare `uvicorn` command — the `.venv` was created at a different path and moved, so the `uvicorn.exe` shim is broken. Invoking it through `python -m` bypasses that shim.

### Frontend (Vite + React)

From `frontend/`:

```
npm run dev
```

Serves on `http://localhost:5173`.

## Data pipeline

Run these from `backend/`, with the virtualenv activated, in order:

```
python -m app.jobs.ingest
```

Refreshes price history and fundamentals for the tracked universe (whatever's currently active in the database). The first time this runs, it also seeds tickers from `TICKER_UNIVERSE` in `.env` - after that, `.env` is never consulted again for those symbols. From then on, what's tracked is controlled entirely by discovery/promote and untrack (see below), not by editing `.env`.

```
python -m app.scoring.aggregator
```

Runs the persona signal sources over the tracked universe and computes an aggregate score per ticker. Must be run after ingestion, since it reads from the data ingestion populates.

## Discovering new tickers

```
python -m app.jobs.discover
```

Screens the market (via Nasdaq's screener) for tickers above `DISCOVERY_MIN_MARKET_CAP` that aren't already tracked, ingests and scores up to `DISCOVERY_MAX_CANDIDATES` of them with the same persona sources used above, and leaves them as inactive candidates - they don't appear on the board until promoted.

The same actions are available over the API (used by the frontend's Discover tab):

- `POST /api/discovery` - runs the discovery job
- `GET /api/discovery/candidates` - lists undecided candidates, ranked by score
- `POST /api/tickers/{symbol}/promote` - adds a candidate to the tracked universe and refreshes its data immediately
- `POST /api/tickers/{symbol}/untrack` - removes a ticker from the tracked universe (its history is kept, not deleted)
