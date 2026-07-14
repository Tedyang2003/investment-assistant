# Scoring Model

How `SignalSourceConfig`, `SignalScore`, and `AggregateScore` relate, and what the
numbers actually mean.

## What the scores mean

**`SignalScore.score`** (per source, per ticker) — a number from **-1.0 to +1.0**
representing how bullish or bearish *that one lens* is on that ticker:
- **+1.0** = strongly favorable by that source's criteria (e.g., for the value
  persona: cheap relative to fundamentals)
- **0** = neutral / no strong opinion
- **-1.0** = strongly unfavorable (e.g., overpriced, deteriorating)

Each source computes this independently using its own rules. So for one ticker you
might see `persona.value: +0.7` (looks cheap) but `persona.momentum: -0.3` (price
has been sliding) — that divergence is the "different investors, different
opinions" board experience.

**`SignalScore.confidence`** (0 to 1) — separate from the score itself, this says
how *sure* that source is, given the data it had. If a ticker is missing half its
fundamentals fields, a persona might still produce a score but with low
confidence, so shaky scores can be discounted rather than treated the same as
well-supported ones.

**`SignalScore.rationale`** — the "show your work" field: a dict like
`{"pe_ratio": 15.2, "pe_vs_sector_avg": -0.3}` so the detail page can explain
*why* a source landed on its score, not just show the number.

**`AggregateScore.aggregate_score`** — the single combined number per ticker that
the board sorts by. It's a weighted average across whichever sources are
currently enabled. In MVP with only the four personas enabled, it's just their
average; later when 13F-tracking or analyst-consensus sources get added, they
feed into this same average, with weights adjustable per source.

**`AggregateScore.source_count`** — how many sources actually contributed a score
for that ticker (not all sources may have enough data for every ticker) — lets
the board distinguish "strong multi-source consensus" from "one lonely opinion."

## How the three tables link together

None of it is a hard foreign-key chain — it's a **pipeline where each stage reads
the previous stage's output**, joined by shared keys (`source_id` and
`ticker_symbol`), not DB constraints:

```
SignalSourceConfig          SignalScore                    AggregateScore
(1 row per source)          (1 row per ticker+source)       (1 row per ticker)

source_id: "persona.value"  ticker_symbol: "AAPL"           ticker_symbol: "AAPL"
enabled: true          ┐    source_id: "persona.value"      aggregate_score: 0.35
weight: 1.0            │    score: 0.7                 ┐    source_count: 3
                       ─┼──► ...                        │
source_id:"persona.growth"  ticker_symbol: "AAPL"        ├──► (weighted combine)
enabled: true           │   source_id: "persona.growth"  │
weight: 1.5            ─┘   score: 0.1                  ─┘
                             ...
```

The Aggregation Engine (Phase 5, not built yet) does this each time it runs:

1. **Read `SignalSourceConfig`** → get the list of `enabled=true` source_ids and
   each one's `weight` (e.g. `persona.value` → 1.0, `persona.growth` → 1.5). This
   is the *only* thing config controls — which sources run, and how much each
   counts.
2. **For each enabled source**, call its `compute_scores(tickers, ...)` → get
   back `SignalScore` rows, one per ticker that source could score → upsert into
   `signal_scores`, keyed on `(ticker_symbol, source_id)` — re-running always
   overwrites last time's number for that pair, never accumulates duplicates.
3. **For each ticker**, pull all its `SignalScore` rows whose `source_id` is
   currently enabled, compute a weighted average using each row's matching
   `SignalSourceConfig.weight`, and write one row to `aggregate_scores`.
   `source_count` records how many scores actually existed for that ticker (a
   ticker might be missing a persona's score if data was insufficient).

The "link" between config and score is just: **config says which `source_id`s to
trust and how much; score rows are matched to that config by having the same
`source_id` string.** There's no DB constraint enforcing this match — deliberately,
so a new source can start producing `SignalScore` rows before a corresponding
`SignalSourceConfig` row even exists (it'll just run with default weight/enabled
until configured). This is enforced by the aggregator's logic, not the schema.
