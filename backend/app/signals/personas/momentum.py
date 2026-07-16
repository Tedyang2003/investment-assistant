from datetime import datetime

from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.storage.market_data_access import MarketDataAccess

# The long-horizon average this persona treats as the established trend line.
# 50 bars is a deliberately medium-term window - short enough to react to a
# real trend change, long enough not to be swayed by short-term noise.
LONG_WINDOW = 50

# The short-horizon average that stands in for "today" instead of a single
# day's raw close. A lone close can spike from an earnings pop, a headline,
# or a low-volume weird print - averaging it over 10 bars filters that out
# while still reacting within about two trading weeks to a real shift. This
# mirrors the classic moving-average-crossover pattern (e.g. the 50/200-day
# "golden/death cross"), just at a shorter horizon suited to this persona.
SHORT_WINDOW = 10

# % deviation of the short-window average from the long-window average at
# which the score maxes out at +-1.0. 10% is a meaningfully large, round,
# explainable move - not a statistically fitted number.
MOMENTUM_ANCHOR = 0.10

# Bars of history requested per ticker. Only LONG_WINDOW are needed to
# compute both averages at all; the rest exist purely to make the confidence
# read ("how much history backs this trend?") more informative than a flat
# value.
IDEAL_HISTORY_BARS = 200


def _momentum_score(short_sma: float, long_sma: float) -> float:
    """Linear scale: short_sma == long_sma -> 0.0, +-MOMENTUM_ANCHOR deviation -> +-1.0."""
    pct_from_long = (short_sma - long_sma) / long_sma
    raw = pct_from_long / MOMENTUM_ANCHOR
    return max(-1.0, min(1.0, raw))


class MomentumPersona(SignalSource):
    """Trend-following persona: a short-term average meaningfully above the
    long-term average is bullish (ride the uptrend), meaningfully below is
    bearish - a moving-average crossover, not a single day vs. an average."""

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id="persona.momentum",
            display_name="Momentum",
            category="persona",
            description=(
                f"Bullish when the {SHORT_WINDOW}-bar average close sits above the {LONG_WINDOW}-bar "
                "average close, bearish when below, linear in the % deviation between the two "
                f"where 0% is neutral and +/-{MOMENTUM_ANCHOR:.0%} deviation is maximally "
                "bullish/bearish (+-1.0). Confidence reflects how much price history backs the "
                f"read, out of an ideal {IDEAL_HISTORY_BARS} bars."
            ),
            version="0.2.0",
        )

    def required_fields(self) -> list[str]:
        return ["close"]

    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]:
        scores = []
        for ticker in tickers:
            bars = data_access.get_price_history(ticker, limit=IDEAL_HISTORY_BARS)
            if len(bars) < LONG_WINDOW:
                continue

            long_sma = sum(bar.close for bar in bars[:LONG_WINDOW]) / LONG_WINDOW
            short_sma = sum(bar.close for bar in bars[:SHORT_WINDOW]) / SHORT_WINDOW

            score = _momentum_score(short_sma, long_sma)
            confidence = min(1.0, len(bars) / IDEAL_HISTORY_BARS)

            scores.append(
                SignalScore(
                    ticker=ticker,
                    source_id=self.metadata.source_id,
                    score=score,
                    confidence=confidence,
                    rationale={
                        "short_sma": short_sma,
                        "long_sma": long_sma,
                        "short_window": SHORT_WINDOW,
                        "long_window": LONG_WINDOW,
                        "momentum_anchor": MOMENTUM_ANCHOR,
                        "bars_available": len(bars),
                    },
                    computed_at=datetime.now(),
                )
            )
        return scores
