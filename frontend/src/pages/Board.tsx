import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type SortingState,
} from '@tanstack/react-table'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { fetchTickers, untrackTicker } from '../api/client'
import type { TickerBoardRow } from '../api/types'

// Above this spread, the weighted average is treated as hiding real
// cross-persona tension rather than summarizing agreement - see
// "Design choice: spread, not conditional gating" in Scoring Model.md.
const HIGH_DISAGREEMENT_THRESHOLD = 1.0

const columnHelper = createColumnHelper<TickerBoardRow>()

export function Board() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [sorting, setSorting] = useState<SortingState>([{ id: 'aggregate_score', desc: true }])

  const { data, isLoading, isError } = useQuery({
    queryKey: ['tickers'],
    queryFn: fetchTickers,
  })

  const demoteMutation = useMutation({
    mutationFn: untrackTicker,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['tickers'] }),
  })

  const columns = [
    columnHelper.accessor('symbol', { header: 'Symbol' }),
    columnHelper.accessor('name', { header: 'Name' }),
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
        if (value === null) return <span className="muted">—</span>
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
  ]

  const table = useReactTable({
    data: data ?? [],
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  })

  if (isLoading) return <p>Loading board…</p>
  if (isError) return <p>Failed to load tickers. Is the API running on :8000?</p>

  return (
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
  )
}
