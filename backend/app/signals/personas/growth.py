from datetime import datetime

from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.storage.market_data_access import MarketDataAccess

# Growth is measured relative to 0% (no magic "neutral" rate the way Value has
# a PE/PB threshold) - 0% growth is neutral by construction. This anchor sets
# how much growth counts as "maximally bullish" (and its negation "maximally
# bearish"): +20% YoY -> +1.0, 0% -> 0.0, -20% YoY -> -1.0, linear between.
GROWTH_ANCHOR = 0.20

# A single quarter's YoY growth beyond this magnitude is implausible as an
# organic figure and more likely contaminated by a one-off (tax benefit,
# impairment, gain/loss on investments, etc - see docs/personas/growth.md).
# The score is already clamped to +-1.0 by GROWTH_ANCHOR either way; this only
# discounts how much that field counts toward confidence.
OUTLIER_BAND = 0.60
OUTLIER_CONFIDENCE_WEIGHT = 0.5

# Revenue and earnings growth pointing in meaningfully opposite directions is
# itself a cheap, computable red flag that something other than "the core
# business changed" is going on, independent of whether either number alone
# looks extreme.
DIVERGENCE_MAGNITUDE_THRESHOLD = 0.15
DIVERGENCE_CONFIDENCE_FACTOR = 0.7


def _growth_score(growth: float) -> float:
    """Linear scale: growth=0 -> 0.0, growth=+GROWTH_ANCHOR -> +1.0, growth=-GROWTH_ANCHOR -> -1.0."""
    raw = growth / GROWTH_ANCHOR
    return max(-1.0, min(1.0, raw))


def _field_confidence_weight(growth: float) -> float:
    """Full weight unless the figure is implausibly large, in which case it's
    treated as likely distorted by a one-off and discounted."""
    return OUTLIER_CONFIDENCE_WEIGHT if abs(growth) > OUTLIER_BAND else 1.0


def _is_divergent(revenue: float | None, earnings: float | None) -> bool:
    """True when revenue and earnings growth point in opposite directions and
    both exceed the divergence threshold - the SOFI-style case where revenue
    was up ~40% YoY while earnings were down ~48% YoY in the same quarter."""
    if revenue is None or earnings is None:
        return False
    return (
        revenue >= DIVERGENCE_MAGNITUDE_THRESHOLD and earnings <= -DIVERGENCE_MAGNITUDE_THRESHOLD
    ) or (revenue <= -DIVERGENCE_MAGNITUDE_THRESHOLD and earnings >= DIVERGENCE_MAGNITUDE_THRESHOLD)


class GrowthPersona(SignalSource):
    """Strong-growth persona: rising revenue/earnings YoY is bullish, shrinking
    revenue/earnings is bearish, scaled linearly around 0% growth as neutral."""

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id="persona.growth",
            display_name="Growth",
            category="persona",
            description=(
                "Bullish when revenue and/or earnings are growing YoY. Scores revenue_growth_yoy "
                "and earnings_growth_yoy each on a linear scale where 0% growth is neutral, "
                f"+{GROWTH_ANCHOR:.0%} YoY or more is maximally bullish (+1.0), and "
                f"-{GROWTH_ANCHOR:.0%} YoY or worse is maximally bearish (-1.0), averaged across "
                f"whichever of the two are available. A single figure beyond +/-{OUTLIER_BAND:.0%} "
                "is treated as likely one-off-distorted and its confidence weight halved; revenue "
                "and earnings growth diverging in direction by more than "
                f"+/-{DIVERGENCE_MAGNITUDE_THRESHOLD:.0%} further discounts confidence."
            ),
            version="0.1.0",
        )

    def required_fields(self) -> list[str]:
        return ["revenue_growth_yoy", "earnings_growth_yoy"]

    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]:
        scores = []
        for ticker in tickers:
            fundamentals = data_access.get_latest_fundamentals(ticker)
            if fundamentals is None:
                continue
            if fundamentals.revenue_growth_yoy is None and fundamentals.earnings_growth_yoy is None:
                continue

            revenue = fundamentals.revenue_growth_yoy
            earnings = fundamentals.earnings_growth_yoy

            components = []
            weights = []
            if revenue is not None:
                components.append(_growth_score(revenue))
                weights.append(_field_confidence_weight(revenue))
            if earnings is not None:
                components.append(_growth_score(earnings))
                weights.append(_field_confidence_weight(earnings))
            score = sum(components) / len(components)

            confidence = sum(weights) / 2
            divergent = _is_divergent(revenue, earnings)
            if divergent:
                confidence *= DIVERGENCE_CONFIDENCE_FACTOR

            scores.append(
                SignalScore(
                    ticker=ticker,
                    source_id=self.metadata.source_id,
                    score=score,
                    confidence=confidence,
                    rationale={
                        "revenue_growth_yoy": revenue,
                        "earnings_growth_yoy": earnings,
                        "growth_anchor": GROWTH_ANCHOR,
                        "outlier_band": OUTLIER_BAND,
                        "growth_divergence_flag": divergent,
                    },
                    computed_at=datetime.now(),
                )
            )
        return scores
