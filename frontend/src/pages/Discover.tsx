import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchDiscoveryCandidates, promoteTicker } from '../api/client'
import { FilterBar } from '../components/FilterBar'
import { PaginationControls } from '../components/PaginationControls'

const PAGE_SIZE = 25

function formatMarketCap(value: number): string {
  if (value >= 1e12) return `$${(value / 1e12).toFixed(2)}T`
  if (value >= 1e9) return `$${(value / 1e9).toFixed(2)}B`
  if (value >= 1e6) return `$${(value / 1e6).toFixed(2)}M`
  return `$${value.toFixed(0)}`
}

function formatPrice(value: number): string {
  return `$${value.toFixed(2)}`
}

export function Discover() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [page, setPage] = useState(0)

  const [searchText, setSearchText] = useState('')
  const [assetTypeFilter, setAssetTypeFilter] = useState('')
  const [exchangeFilter, setExchangeFilter] = useState('')
  const [minMarketCapBillions, setMinMarketCapBillions] = useState('2')
  const [minScore, setMinScore] = useState('')
  const [maxScore, setMaxScore] = useState('')

  const parsedMinMarketCapBillions = Number(minMarketCapBillions)
  const minMarketCap =
    minMarketCapBillions.trim() !== '' && Number.isFinite(parsedMinMarketCapBillions)
      ? parsedMinMarketCapBillions * 1e9
      : null

  // Refetches automatically whenever minMarketCap changes - a live view filter over
  // whatever's already been discovered. Discovery itself now runs automatically in
  // the background (see backend/app/scheduler.py) - this page only ever filters and
  // displays the pool, it never triggers a scan.
  const { data, isLoading, isFetching, isError } = useQuery({
    queryKey: ['discovery-candidates', minMarketCap],
    queryFn: () => fetchDiscoveryCandidates(minMarketCap),
    refetchInterval: 10000,
  })

  const promoteMutation = useMutation({
    mutationFn: promoteTicker,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['discovery-candidates'] })
      queryClient.invalidateQueries({ queryKey: ['tickers'] })
    },
  })

  // Derived from whatever exchange values are actually present in the loaded data,
  // rather than a hardcoded list - yfinance's exchange codes (NMS, NYQ, PCX, ...)
  // don't match the Nasdaq screener's own exchange query values, so guessing at a
  // fixed option list would silently never match anything.
  const exchangeOptions = data
    ? Array.from(new Set(data.map((c) => c.exchange).filter((e): e is string => e !== null))).sort()
    : []

  const parsedMinScore = Number(minScore)
  const parsedMaxScore = Number(maxScore)
  const hasMinScore = minScore.trim() !== '' && Number.isFinite(parsedMinScore)
  const hasMaxScore = maxScore.trim() !== '' && Number.isFinite(parsedMaxScore)

  const filteredData = (data ?? []).filter((candidate) => {
    const query = searchText.trim().toLowerCase()
    const matchesSearch =
      query === '' || candidate.symbol.toLowerCase().includes(query) || candidate.name.toLowerCase().includes(query)
    const matchesAssetType = assetTypeFilter === '' || candidate.asset_type === assetTypeFilter
    const matchesExchange = exchangeFilter === '' || candidate.exchange === exchangeFilter
    // Same rule the backend already applies to market cap: a candidate that can't be
    // confirmed to fall inside the range (no score yet) is hidden while a bound is set,
    // rather than guessed at.
    const matchesScore =
      (!hasMinScore && !hasMaxScore) ||
      (candidate.aggregate_score !== null &&
        (!hasMinScore || candidate.aggregate_score >= parsedMinScore) &&
        (!hasMaxScore || candidate.aggregate_score <= parsedMaxScore))

    return matchesSearch && matchesAssetType && matchesExchange && matchesScore
  })

  const pageCount = Math.max(1, Math.ceil(filteredData.length / PAGE_SIZE))
  const currentPage = Math.min(page, pageCount - 1)
  const pagedData = filteredData.slice(currentPage * PAGE_SIZE, currentPage * PAGE_SIZE + PAGE_SIZE)

  return (
    <div>
      <FilterBar
        searchText={searchText}
        onSearchTextChange={setSearchText}
        assetTypeFilter={assetTypeFilter}
        onAssetTypeFilterChange={setAssetTypeFilter}
        exchangeFilter={exchangeFilter}
        onExchangeFilterChange={setExchangeFilter}
        exchangeOptions={exchangeOptions}
        minMarketCapBillions={minMarketCapBillions}
        onMinMarketCapBillionsChange={setMinMarketCapBillions}
        minScore={minScore}
        onMinScoreChange={setMinScore}
        maxScore={maxScore}
        onMaxScoreChange={setMaxScore}
        entriesCount={filteredData.length}
        isFetching={isFetching && !isLoading}
      />

      <PaginationControls
        currentPage={currentPage}
        pageCount={pageCount}
        canPrev={currentPage > 0}
        canNext={currentPage < pageCount - 1}
        onPrev={() => setPage((p) => Math.max(0, p - 1))}
        onNext={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
      />

      {isLoading && (
        <div className="loading-center">
          <span className="spinner spinner-lg" />
          <span className="muted">Loading candidates…</span>
        </div>
      )}
      {isError && <p>Failed to load candidates. Is the API running on :8000?</p>}

      {data && data.length === 0 && (
        <p className="muted">No undecided candidates yet - discovery runs automatically in the background.</p>
      )}

      {data && data.length > 0 && filteredData.length === 0 && (
        <p className="muted">No candidates match your filters.</p>
      )}

      {filteredData.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Symbol</th>
                <th>Name</th>
                <th>Price</th>
                <th>Score</th>
                <th>Market Cap</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {pagedData.map((candidate) => (
                <tr key={candidate.symbol} onClick={() => navigate(`/tickers/${candidate.symbol}`)}>
                  <td>{candidate.symbol}</td>
                  <td>{candidate.name}</td>
                  <td>
                    {candidate.current_price != null ? (
                      formatPrice(candidate.current_price)
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td>
                    {candidate.aggregate_score != null ? (
                      <span className={candidate.aggregate_score >= 0 ? 'score-positive' : 'score-negative'}>
                        {candidate.aggregate_score.toFixed(2)}
                      </span>
                    ) : (
                      <span className="muted">not yet scored</span>
                    )}
                  </td>
                  <td>
                    {candidate.market_cap != null ? (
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
        </div>
      )}
    </div>
  )
}
