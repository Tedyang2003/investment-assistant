import requests

from app.discovery.provider import DiscoveredTickerCandidate, DiscoveryCriteria, DiscoveryProvider

_SCREENER_URL = "https://api.nasdaq.com/api/screener/stocks"

# Nasdaq's screener API is unofficial and 403s without a browser-like User-Agent.
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


# Concrete DiscoveryProvider backed by Nasdaq's screener endpoint. The discovery
# job depends only on DiscoveryProvider - this class is the one place Nasdaq's
# API shape (string-encoded marketCap, undocumented ordering) is allowed to leak in.
class NasdaqScreenerProvider(DiscoveryProvider):
    def find_candidates(self, criteria: DiscoveryCriteria) -> list[DiscoveredTickerCandidate]:
        params = {"tableonly": "true", "download": "true"}
        if criteria.exchange is not None:
            params["exchange"] = criteria.exchange

        # download=true is required to get any rows back at all (without it the
        # endpoint returns an empty list), but it also makes the API's own limit/
        # offset params no-ops - it always returns the full listing for the given
        # exchange (~4000+ rows for NASDAQ alone). So min_market_cap/max_candidates
        # are enforced entirely client-side below, not via request params.
        response = requests.get(_SCREENER_URL, headers=_HEADERS, params=params, timeout=15)
        response.raise_for_status()
        rows = (response.json().get("data") or {}).get("rows") or []

        candidates = []
        for row in rows:
            symbol = row.get("symbol")
            if not symbol:
                continue

            market_cap = _parse_float(row.get("marketCap"))
            if criteria.min_market_cap is not None and (market_cap is None or market_cap < criteria.min_market_cap):
                continue

            candidates.append(
                DiscoveredTickerCandidate(
                    symbol=symbol,
                    name=row.get("name") or symbol,
                    sector=row.get("sector") or None,
                    market_cap=market_cap,
                    country=row.get("country") or None,
                )
            )

        # Nasdaq's own row ordering isn't documented as market-cap descending, so we
        # sort ourselves. Deliberately NOT capping to max_candidates here - that cap
        # means "how many *new* candidates to ingest this run", which only run_discovery
        # can determine once it knows which of these are already known. Truncating here
        # would return the same top-N every call, making it impossible to ever discover
        # anything past whatever's already been found.
        candidates.sort(key=lambda c: c.market_cap or 0.0, reverse=True)
        return candidates


def _parse_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
