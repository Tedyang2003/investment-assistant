import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchDiscoveryCandidates, promoteTicker, triggerDiscovery } from '../api/client'

function formatMarketCap(value: number): string {
  if (value >= 1e12) return `$${(value / 1e12).toFixed(2)}T`
  if (value >= 1e9) return `$${(value / 1e9).toFixed(2)}B`
  if (value >= 1e6) return `$${(value / 1e6).toFixed(2)}M`
  return `$${value.toFixed(0)}`
}

export function Discover() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()

  const [exchange, setExchange] = useState('')
  const [minMarketCapBillions, setMinMarketCapBillions] = useState('2')
  const [maxCandidates, setMaxCandidates] = useState('25')

  const parsedMinMarketCapBillions = Number(minMarketCapBillions)
  const minMarketCap =
    minMarketCapBillions.trim() !== '' && Number.isFinite(parsedMinMarketCapBillions)
      ? parsedMinMarketCapBillions * 1e9
      : null

  // Refetches automatically whenever minMarketCap changes - a live view filter over
  // whatever's already been discovered, no rescan needed. Run Discovery (below) is a
  // separate, deliberate action that goes and finds new candidates to add to that pool.
  const { data, isLoading, isError } = useQuery({
    queryKey: ['discovery-candidates', minMarketCap],
    queryFn: () => fetchDiscoveryCandidates(minMarketCap),
  })

  const discoverMutation = useMutation({
    mutationFn: triggerDiscovery,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['discovery-candidates'] }),
  })

  function runDiscovery() {
    const parsedMaxCandidates = Number(maxCandidates)
    discoverMutation.mutate({
      exchange: exchange === '' ? null : exchange,
      min_market_cap: minMarketCap,
      max_candidates:
        maxCandidates.trim() !== '' && Number.isInteger(parsedMaxCandidates) && parsedMaxCandidates > 0
          ? parsedMaxCandidates
          : null,
    })
  }

  const promoteMutation = useMutation({
    mutationFn: promoteTicker,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['discovery-candidates'] })
      queryClient.invalidateQueries({ queryKey: ['tickers'] })
    },
  })

  return (
    <div>
      <div className="chart-toolbar">
        <div className="chart-toolbar-group">
          <label htmlFor="discover-exchange" className="muted">Market</label>
          <select id="discover-exchange" value={exchange} onChange={(e) => setExchange(e.target.value)}>
            <option value="">All</option>
            <option value="nasdaq">NASDAQ</option>
            <option value="nyse">NYSE</option>
            <option value="amex">AMEX</option>
          </select>
        </div>
        <div className="chart-toolbar-group">
          <label htmlFor="discover-min-cap" className="muted">Min market cap ($B)</label>
          <input
            id="discover-min-cap"
            type="number"
            min="0"
            step="0.5"
            value={minMarketCapBillions}
            onChange={(e) => setMinMarketCapBillions(e.target.value)}
            style={{ width: 70 }}
          />
        </div>
        <div className="chart-toolbar-group">
          <label htmlFor="discover-max-candidates" className="muted">Max new per run</label>
          <input
            id="discover-max-candidates"
            type="number"
            min="1"
            step="5"
            value={maxCandidates}
            onChange={(e) => setMaxCandidates(e.target.value)}
            style={{ width: 60 }}
          />
        </div>
        <button className="chart-toolbar-btn" onClick={runDiscovery} disabled={discoverMutation.isPending}>
          {discoverMutation.isPending ? 'Screening…' : 'Run Discovery'}
        </button>
        {discoverMutation.isError && <span className="muted">Discovery run failed.</span>}
      </div>

      {isLoading && <p>Loading candidates…</p>}
      {isError && <p>Failed to load candidates. Is the API running on :8000?</p>}

      {data && data.length === 0 && (
        <p className="muted">No undecided candidates. Run discovery to screen for new ones.</p>
      )}

      {data && data.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Name</th>
              <th>Score</th>
              <th>Market Cap</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {data.map((candidate) => (
              <tr key={candidate.symbol} onClick={() => navigate(`/tickers/${candidate.symbol}`)}>
                <td>{candidate.symbol}</td>
                <td>{candidate.name}</td>
                <td>
                  {candidate.aggregate_score !== null ? (
                    <span className={candidate.aggregate_score >= 0 ? 'score-positive' : 'score-negative'}>
                      {candidate.aggregate_score.toFixed(2)}
                    </span>
                  ) : (
                    <span className="muted">not yet scored</span>
                  )}
                </td>
                <td>
                  {candidate.market_cap !== null ? (
                    formatMarketCap(candidate.market_cap)
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
                <td>
                  <button
                    className="chart-toolbar-btn"
                    onClick={(e) => {
                      e.stopPropagation()
                      promoteMutation.mutate(candidate.symbol)
                    }}
                    disabled={promoteMutation.isPending}
                  >
                    Promote
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
