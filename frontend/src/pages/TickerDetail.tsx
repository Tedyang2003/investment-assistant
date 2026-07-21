import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { fetchTickerDetail } from '../api/client'
import type { SignalScoreOut } from '../api/types'
import { PriceChart } from '../components/PriceChart'

// Rationale values are a mix of raw floats (e.g. 305.9670013427734) and plain
// counts (e.g. bars_available: 200) - round the former to 2dp, leave whole
// numbers and non-numeric values (booleans, strings) untouched.
function formatRationaleValue(value: unknown): string {
  if (typeof value === 'number' && !Number.isInteger(value)) {
    return String(Math.round(value * 100) / 100)
  }
  return String(value)
}

function PersonaCard({ score }: { score: SignalScoreOut }) {
  const rationaleEntries = Object.entries(score.rationale)
  return (
    <div className="persona-card">
      <h3>{score.display_name}</h3>
      <p>
        <span className={score.score >= 0 ? 'score-positive' : 'score-negative'}>{score.score.toFixed(2)}</span>
        {score.confidence !== null && (
          <span className="muted"> · confidence {(score.confidence * 100).toFixed(0)}%</span>
        )}
        {score.stale && <span className="badge-warning" style={{ marginLeft: 8 }}>⚠ stale</span>}
      </p>
      {rationaleEntries.length > 0 && (
        <ul className="rationale-list">
          {rationaleEntries.map(([key, value]) => (
            <li key={key}>
              <span>
                {key
                  .toLowerCase()
                  .split('_')
                  .map(word => word.charAt(0).toUpperCase() + word.slice(1))
                  .join(' ')}
              </span>
              <span>{formatRationaleValue(value)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function TickerDetail() {
  const { symbol = '' } = useParams<{ symbol: string }>()
  const navigate = useNavigate()

  const { data, isLoading, isError } = useQuery({
    queryKey: ['ticker', symbol],
    queryFn: () => fetchTickerDetail(symbol),
    enabled: symbol !== '',
    refetchInterval: 10000

  })

  return (
    <div>
      <a className="back-link" href="#" onClick={(e) => { e.preventDefault(); navigate(-1) }}>
        ← Back
      </a>

      {isLoading && <p>Loading {symbol}…</p>}
      {isError && <p>Failed to load {symbol}.</p>}

      {data && (
        <>
          <h1 style={{ margin: '0 0 4px' }}>
            {data.symbol} <span className="muted">— {data.name}</span>
          </h1>
          <p style={{ marginTop: 0 }}>
            {data.aggregate_score !== null ? (
              <span className={data.aggregate_score >= 0 ? 'score-positive' : 'score-negative'}>
                {data.aggregate_score.toFixed(2)}
              </span>
            ) : (
              <span className="muted">not yet scored</span>
            )}
            {' · '}
            <span className="muted">{data.source_count} sources</span>
            {data.disagreement !== null && (
              <>
                {' · '}
                <span className="muted">disagreement {data.disagreement.toFixed(2)}</span>
              </>
            )}
          </p>

          {data.price_history.length > 1 && (
            <div style={{ margin: '20px 0' }}>
              <PriceChart data={data.price_history} />
            </div>
          )}

          <h2 style={{ fontSize: '1.1rem' }}>Per-source breakdown</h2>
          {data.scores.length === 0 && <p className="muted">No source has scored this ticker yet.</p>}
          <div className="persona-grid">
            {data.scores.map((score) => (
              <PersonaCard key={score.source_id} score={score} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
