import axios from 'axios'
import type { DiscoveryCandidateOut, DiscoveryRequest, SignalSourceOut, TickerBoardRow, TickerDetail } from './types'

const client = axios.create({ baseURL: '/' })

export async function fetchTickers(): Promise<TickerBoardRow[]> {
  const { data } = await client.get<TickerBoardRow[]>('/api/tickers')
  return data
}

export async function fetchTickerDetail(symbol: string): Promise<TickerDetail> {
  const { data } = await client.get<TickerDetail>(`/api/tickers/${symbol}`)
  return data
}

export async function fetchSignalSources(): Promise<SignalSourceOut[]> {
  const { data } = await client.get<SignalSourceOut[]>('/api/signal-sources')
  return data
}

export async function triggerIngest(): Promise<void> {
  await client.post('/api/ingest')
}

export async function triggerRecompute(): Promise<void> {
  await client.post('/api/scores/recompute')
}

export async function fetchDiscoveryCandidates(minMarketCap?: number | null): Promise<DiscoveryCandidateOut[]> {
  const { data } = await client.get<DiscoveryCandidateOut[]>('/api/discovery/candidates', {
    params: minMarketCap != null ? { min_market_cap: minMarketCap } : {},
  })
  return data
}

export async function triggerDiscovery(filters?: DiscoveryRequest): Promise<void> {
  await client.post('/api/discovery', filters ?? {})
}

export async function promoteTicker(symbol: string): Promise<void> {
  await client.post(`/api/tickers/${symbol}/promote`)
}

export async function untrackTicker(symbol: string): Promise<void> {
  await client.post(`/api/tickers/${symbol}/untrack`)
}
