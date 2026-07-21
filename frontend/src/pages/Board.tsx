import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getPaginationRowModel,
  getSortedRowModel,
  useReactTable,
  type PaginationState,
  type SortingState,
} from '@tanstack/react-table'
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchTickers, untrackTicker } from '../api/client'
import type { TickerBoardRow } from '../api/types'
import { FilterBar } from '../components/FilterBar'
import { PaginationControls } from '../components/PaginationControls'

// Above this spread, the weighted average is treated as hiding real
// cross-persona tension rather than summarizing agreement - see
// "Design choice: spread, not conditional gating" in Scoring Model.md.
const HIGH_DISAGREEMENT_THRESHOLD = 1.0
const PAGE_SIZE = 25

const columnHelper = createColumnHelper<TickerBoardRow>()

export function Board() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [sorting, setSorting] = useState<SortingState>([{ id: 'aggregate_score', desc: true }])
  const [pagination, setPagination] = useState<PaginationState>({ pageIndex: 0, pageSize: PAGE_SIZE })

  const [searchText, setSearchText] = useState('')
  const [assetTypeFilter, setAssetTypeFilter] = useState('')
  const [exchangeFilter, setExchangeFilter] = useState('')
  const [minMarketCapBillions, setMinMarketCapBillions] = useState('')
  const [minScore, setMinScore] = useState('')
  const [maxScore, setMaxScore] = useState('')

  const { data, isLoading, isFetching, isError } = useQuery({
    queryKey: ['tickers'],
    queryFn: fetchTickers,
    refetchInterval: 10000,
  })

  // Board's whole dataset is already bounded (list_board's default limit is 100),
  // so unlike Discover's server-side market-cap floor, every filter here is applied
  // client-side over the already-fetched data - no separate query param needed.
  const exchangeOptions = data
    ? Array.from(new Set(data.map((t) => t.exchange).filter((e): e is string => e !== null))).sort()
    : []

  const parsedMinMarketCapBillions = Number(minMarketCapBillions)
  const hasMinMarketCap = minMarketCapBillions.trim() !== '' && Number.isFinite(parsedMinMarketCapBillions)
  const minMarketCap = hasMinMarketCap ? parsedMinMarketCapBillions * 1e9 : null

  const parsedMinScore = Number(minScore)
  const parsedMaxScore = Number(maxScore)
  const hasMinScore = minScore.trim() !== '' && Number.isFinite(parsedMinScore)
  const hasMaxScore = maxScore.trim() !== '' && Number.isFinite(parsedMaxScore)

  // Memoized for the same reason columns is below - react-table watches data's
  // identity too, so recomputing a new array here on every render (even when the
  // filters/underlying data haven't actually changed) feeds the same auto-reset
  // risk. Only recomputes when something that could actually change the result does.
  const filteredData = useMemo(
    () =>
      (data ?? []).filter((ticker) => {
        const query = searchText.trim().toLowerCase()
        const matchesSearch =
          query === '' || ticker.symbol.toLowerCase().includes(query) || ticker.name.toLowerCase().includes(query)
        const matchesAssetType = assetTypeFilter === '' || ticker.asset_type === assetTypeFilter
        const matchesExchange = exchangeFilter === '' || ticker.exchange === exchangeFilter
        const matchesMarketCap =
          minMarketCap === null || (ticker.market_cap !== null && ticker.market_cap >= minMarketCap)
        const matchesScore =
          (!hasMinScore || ticker.aggregate_score >= parsedMinScore) &&
          (!hasMaxScore || ticker.aggregate_score <= parsedMaxScore)

        return matchesSearch && matchesAssetType && matchesExchange && matchesMarketCap && matchesScore
      }),
    [data, searchText, assetTypeFilter, exchangeFilter, minMarketCap, hasMinScore, hasMaxScore, parsedMinScore, parsedMaxScore],
  )

  const demoteMutation = useMutation({
    mutationFn: untrackTicker,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['tickers'] }),
  })

  // Memoized so the column defs are a stable reference across renders - react-table
  // watches columns/data identity to decide when to auto-reset pagination, so an
  // unmemoized array here (recreated fresh every render) makes it think columns
  // changed on every render, re-triggering that reset, causing another render,
  // recreating columns again... an infinite loop. Depends only on the two pieces of
  // demoteMutation actually used inside (mutate is a stable reference from
  // react-query; isPending is a plain boolean), not the whole mutation object,
  // which is a new reference every render.
  const columns = useMemo(
    () => [
      columnHelper.accessor('symbol', { header: 'Symbol' }),
      columnHelper.accessor('name', { header: 'Name' }),
      columnHelper.accessor('current_price', {
        header: 'Price',
        cell: (info) => {
          const value = info.getValue()
          return value != null ? `$${value.toFixed(2)}` : <span className="muted">—</span>
        },
      }),
      columnHelper.accessor('aggregate_score', {
        header: 'Score',
        cell: (info) => {
          const value = info.getValue()
          return <span className={value >= 0 ? 'score-positive' : 'score-negative'}>{value.toFixed(2)}</span>
        },
      }),
      columnHelper.accessor('source_count', { header: 'Sources' }),
      columnHelper.accessor('disagreement', {
        header: 'Disagreement',
        cell: (info) => {
          const value = info.getValue()
          if (value == null) return <span className="muted">—</span>
          if (value >= HIGH_DISAGREEMENT_THRESHOLD) {
            return <span className="badge-warning">⚠ {value.toFixed(2)}</span>
          }
          return <span>{value.toFixed(2)}</span>
        },
      }),
      columnHelper.display({
        id: 'actions',
        cell: (info) => (
          <button
            className="chart-toolbar-btn"
            onClick={(e) => {
              e.stopPropagation()
              demoteMutation.mutate(info.row.original.symbol)
            }}
            disabled={demoteMutation.isPending}
          >
            Demote
          </button>
        ),
      }),
    ],
    [demoteMutation.mutate, demoteMutation.isPending],
  )

  // Same self-clamping trick as Discover's pagination: if filteredData shrinks (a
  // filter narrows the results) while sitting on a later page, this pulls the
  // effective page back into range instead of rendering an empty page.
  const pageCount = Math.max(1, Math.ceil(filteredData.length / PAGE_SIZE))
  const currentPageIndex = Math.min(pagination.pageIndex, pageCount - 1)

  const table = useReactTable({
    data: filteredData,
    columns,
    state: { sorting, pagination: { pageIndex: currentPageIndex, pageSize: PAGE_SIZE } },
    onSortingChange: setSorting,
    onPaginationChange: setPagination,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getPaginationRowModel: getPaginationRowModel(),
  })

  if (isError) return <p>Failed to load tickers. Is the API running on :8000?</p>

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
        currentPage={currentPageIndex}
        pageCount={pageCount}
        canPrev={table.getCanPreviousPage()}
        canNext={table.getCanNextPage()}
        onPrev={() => table.previousPage()}
        onNext={() => table.nextPage()}
      />

      {isLoading && (
        <div className="loading-center">
          <span className="spinner spinner-lg" />
          <span className="muted">Loading board…</span>
        </div>
      )}

      {!isLoading && data && data.length > 0 && filteredData.length === 0 && (
        <p className="muted">No tickers match your filters.</p>
      )}

      {!isLoading && filteredData.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              {table.getHeaderGroups().map((headerGroup) => (
                <tr key={headerGroup.id}>
                  {headerGroup.headers.map((header) => (
                    <th key={header.id} onClick={header.column.getToggleSortingHandler()}>
                      {flexRender(header.column.columnDef.header, header.getContext())}
                      {{ asc: ' ▲', desc: ' ▼' }[header.column.getIsSorted() as string] ?? ''}
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => (
                <tr key={row.id} onClick={() => navigate(`/tickers/${row.original.symbol}`)}>
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
