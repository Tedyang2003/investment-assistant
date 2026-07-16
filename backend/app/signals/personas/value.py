from datetime import datetime

from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.storage.market_data_access import MarketDataAccess

# Anchor points for the linear score scale: score is 0 (neutral) exactly at
# the threshold, +1.0 at value=0, and clamps to -1.0 once value >= 2x threshold.
PE_THRESHOLD = 15.0
PB_THRESHOLD = 3.0

# Above this debt/equity ratio, a cheap-looking score is dampened - high
# leverage makes "cheap" a weaker case even if PE/PB look attractive.
DEBT_TO_EQUITY_TEMPER_THRESHOLD = 2.0
TEMPER_FACTOR = 0.7


def _threshold_score(value: float, threshold: float) -> float:
    """Linear scale: value=0 -> +1.0, value=threshold -> 0.0, value=2*threshold -> -1.0."""
    raw = (threshold - value) / threshold
    return max(-1.0, min(1.0, raw))


class ValuePersona(SignalSource):
    """Cheap-relative-to-fundamentals persona: low PE/PB is bullish, high
    debt/equity dampens the score since leverage weakens the "cheap" thesis."""

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id="persona.value",
            display_name="Value",
            category="persona",
            description=(
                "Bullish when cheap relative to fundamentals. Scores PE ratio and PB ratio "
                f"each on a linear scale where 0 is neutral at the threshold (PE={PE_THRESHOLD}, "
                f"PB={PB_THRESHOLD}), +1.0 at value=0, -1.0 at 2x threshold, averaged across "
                f"whichever of the two are available. Debt/equity above {DEBT_TO_EQUITY_TEMPER_THRESHOLD} "
                f"dampens the score by {TEMPER_FACTOR}x (high leverage weakens the cheap thesis)."
            ),
            version="0.1.0",
        )

    def required_fields(self) -> list[str]:
        return ["pe_ratio", "pb_ratio", "debt_to_equity"]

    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]:
        scores = []
        for ticker in tickers:
            fundamentals = data_access.get_latest_fundamentals(ticker)
            if fundamentals is None:
                continue
            if fundamentals.pe_ratio is None and fundamentals.pb_ratio is None:
                continue

            components = []
            if fundamentals.pe_ratio is not None:
                components.append(_threshold_score(fundamentals.pe_ratio, PE_THRESHOLD))
            if fundamentals.pb_ratio is not None:
                components.append(_threshold_score(fundamentals.pb_ratio, PB_THRESHOLD))
            score = sum(components) / len(components)

            tempered = False
            if (
                score > 0
                and fundamentals.debt_to_equity is not None
                and fundamentals.debt_to_equity > DEBT_TO_EQUITY_TEMPER_THRESHOLD
            ):
                score *= TEMPER_FACTOR
                tempered = True

            fields_available = sum(
                1
                for value in (fundamentals.pe_ratio, fundamentals.pb_ratio, fundamentals.debt_to_equity)
                if value is not None
            )
            confidence = fields_available / 3

            scores.append(
                SignalScore(
                    ticker=ticker,
                    source_id=self.metadata.source_id,
                    score=score,
                    confidence=confidence,
                    rationale={
                        "pe_ratio": fundamentals.pe_ratio,
                        "pe_threshold": PE_THRESHOLD,
                        "pb_ratio": fundamentals.pb_ratio,
                        "pb_threshold": PB_THRESHOLD,
                        "debt_to_equity": fundamentals.debt_to_equity,
                        "debt_to_equity_temper_threshold": DEBT_TO_EQUITY_TEMPER_THRESHOLD,
                        "tempered": tempered,
                    },
                    computed_at=datetime.now(),
                )
            )
        return scores
