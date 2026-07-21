// Mirrors backend/app/schemas.py exactly - keep these two in sync by hand
// until an OpenAPI-generated client replaces this file.

export interface TickerBoardRow {
  symbol: string
  name: string
  asset_type: string
  exchange: string | null
  market_cap: number | null
  current_price: number | null
  aggregate_score: number
  source_count: number
  disagreement: number | null
  computed_at: string
}

export interface SignalScoreOut {
  source_id: string
  display_name: string
  score: number
  confidence: number | null
  rationale: Record<string, unknown>
  computed_at: string
  stale: boolean
}

export interface PriceBarOut {
  date: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export interface TickerDetail {
  symbol: string
  name: string
  asset_type: string
  aggregate_score: number | null
  source_count: number
  disagreement: number | null
  scores: SignalScoreOut[]
  price_history: PriceBarOut[]
}

export interface DiscoveryRequest {
  min_market_cap?: number | null
  exchange?: string | null
  max_candidates?: number | null
}

export interface DiscoveryCandidateOut {
  symbol: string
  name: string
  asset_type: string
  exchange: string | null
  market_cap: number | null
  current_price: number | null
  aggregate_score: number | null
  source_count: number
  disagreement: number | null
  discovered_at: string
}

export interface SignalSourceOut {
  source_id: string
  display_name: string
  category: string
  description: string
  version: string
  enabled: boolean
  weight: number
}

