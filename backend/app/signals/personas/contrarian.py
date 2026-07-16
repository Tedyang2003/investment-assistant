from datetime import datetime

from app.signals.base import SignalScore, SignalSource, SignalSourceMetadata
from app.storage.market_data_access import MarketDataAccess

# How many trading days back this persona looks for a sudden move. Deliberately
# much shorter than Momentum's 50/10-bar crossover - this persona is asking
# "did something sharp just happen" (mean-reversion candidate), not "what's
# the medium-term trend," so it needs its own, faster, independent time
# horizon rather than negating Momentum's formula.
LOOKBACK_WINDOW = 5

# % price change over LOOKBACK_WINDOW at which the score maxes out at +-1.0.
# 8% over just 5 trading days is a sharp, unusual move for that short a
# window (a much larger per-day swing than Momentum's 10%-over-50-days
# anchor implies) - round and explainable, not backtested.
REVERSION_ANCHOR = 0.08

# Bars of history requested per ticker, purely to make the confidence read
# more informative than a flat value. Smaller than Momentum's 200-bar ask
# since this signal only cares about very recent behavior, not a
# medium-term baseline.
IDEAL_CONTEXT_BARS = 60


def _contrarian_score(latest_close: float, lookback_close: float) -> float:
    """Inverted linear scale: a drop scores bullish, a rally scores bearish.
    pct_change == 0 -> 0.0, +-REVERSION_ANCHOR move -> -+1.0 (note the flip)."""
    pct_change = (latest_close - lookback_close) / lookback_close
    raw = -(pct_change / REVERSION_ANCHOR)
    return max(-1.0, min(1.0, raw))


class ContrarianPersona(SignalSource):
    """Mean-reversion persona: a sharp recent price drop is bullish ("buy the
    dip", assumes overreaction), a sharp recent rally is bearish ("overbought",
    assumes overextension) - bets against the crowd's most recent move."""

    @property
    def metadata(self) -> SignalSourceMetadata:
        return SignalSourceMetadata(
            source_id="persona.contrarian",
            display_name="Contrarian",
            category="persona",
            description=(
                f"Bullish when price has dropped sharply over the last {LOOKBACK_WINDOW} trading "
                f"days, bearish when it has rallied sharply, linear and inverted in the % change "
                f"where 0% is neutral and +/-{REVERSION_ANCHOR:.0%} over {LOOKBACK_WINDOW} days is "
                "maximally bullish/bearish (+-1.0). A distinct, shorter time horizon than Momentum, "
                "not its negation. Confidence reflects how much recent price history backs the read, "
                f"out of an ideal {IDEAL_CONTEXT_BARS} bars."
            ),
            version="0.1.0",
        )

    def required_fields(self) -> list[str]:
        return ["close"]

    def compute_scores(self, tickers: list[str], data_access: MarketDataAccess) -> list[SignalScore]:
        scores = []
        for ticker in tickers:
            bars = data_access.get_price_history(ticker, limit=IDEAL_CONTEXT_BARS)
            if len(bars) < LOOKBACK_WINDOW + 1:
                continue

            latest_close = bars[0].close
            lookback_close = bars[LOOKBACK_WINDOW].close

            score = _contrarian_score(latest_close, lookback_close)
            confidence = min(1.0, len(bars) / IDEAL_CONTEXT_BARS)

            scores.append(
                SignalScore(
                    ticker=ticker,
                    source_id=self.metadata.source_id,
                    score=score,
                    confidence=confidence,
                    rationale={
                        "latest_close": latest_close,
                        "lookback_close": lookback_close,
                        "lookback_window": LOOKBACK_WINDOW,
                        "reversion_anchor": REVERSION_ANCHOR,
                        "bars_available": len(bars),
                    },
                    computed_at=datetime.now(),
                )
            )
        return scores
