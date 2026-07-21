// Shared Prev/Next pagination controls for Board and Discover. Purely
// presentational - each page's actual paging mechanism differs (Discover slices
// a plain array itself; Board delegates to react-table's getPaginationRowModel),
// but the rendered controls are identical either way.
interface PaginationControlsProps {
  currentPage: number
  pageCount: number
  canPrev: boolean
  canNext: boolean
  onPrev: () => void
  onNext: () => void
}

export function PaginationControls({ currentPage, pageCount, canPrev, canNext, onPrev, onNext }: PaginationControlsProps) {
  return (
    <div className="pagination-bar">
      <button className="chart-toolbar-btn" onClick={onPrev} disabled={!canPrev}>
        Prev
      </button>
      <span className="muted">Page {currentPage + 1} of {pageCount}</span>
      <button className="chart-toolbar-btn" onClick={onNext} disabled={!canNext}>
        Next
      </button>
    </div>
  )
}
