import axios from 'axios'
import type { SignalSourceOut, TickerBoardRow, TickerDetail } from './types'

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
