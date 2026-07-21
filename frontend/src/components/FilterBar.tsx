// Shared filter toolbar for Board and Discover - both pages now expose the same
// fields (symbol/name/asset_type/exchange/market_cap/aggregate_score), so this
// component owns only the markup/controls. Filtering logic itself stays in each
// page, since what "matches" means can differ (e.g. Board's aggregate_score is
// never null, Discover's can be).
interface FilterBarProps {
  searchText: string
  onSearchTextChange: (value: string) => void

  assetTypeFilter: string
  onAssetTypeFilterChange: (value: string) => void

  exchangeFilter: string
  onExchangeFilterChange: (value: string) => void
  exchangeOptions: string[]

  minMarketCapBillions: string
  onMinMarketCapBillionsChange: (value: string) => void

  minScore: string
  onMinScoreChange: (value: string) => void

  maxScore: string
  onMaxScoreChange: (value: string) => void

  entriesCount: number
  isFetching?: boolean
}

export function FilterBar({
  searchText,
  onSearchTextChange,
  assetTypeFilter,
  onAssetTypeFilterChange,
  exchangeFilter,
  onExchangeFilterChange,
  exchangeOptions,
  minMarketCapBillions,
  onMinMarketCapBillionsChange,
  minScore,
  onMinScoreChange,
  maxScore,
  onMaxScoreChange,
  entriesCount,
  isFetching,
}: FilterBarProps) {
  return (
    <div className="chart-toolbar">
      <div className="filter-field">
        <label htmlFor="filter-search">Search</label>
        <input
          id="filter-search"
          type="text"
          placeholder="Symbol or name"
          value={searchText}
          onChange={(e) => onSearchTextChange(e.target.value)}
          style={{ width: 140 }}
        />
      </div>
      <div className="filter-field">
        <label htmlFor="filter-asset-type">Type</label>
        <select id="filter-asset-type" value={assetTypeFilter} onChange={(e) => onAssetTypeFilterChange(e.target.value)}>
          <option value="">All</option>
          <option value="stock">Stock</option>
          <option value="etf">ETF</option>
        </select>
      </div>
      <div className="filter-field">
        <label htmlFor="filter-exchange">Exchange</label>
        <select id="filter-exchange" value={exchangeFilter} onChange={(e) => onExchangeFilterChange(e.target.value)}>
          <option value="">All</option>
          {exchangeOptions.map((ex) => (
            <option key={ex} value={ex}>{ex}</option>
          ))}
        </select>
      </div>
      <div className="filter-field">
        <label htmlFor="filter-min-cap">Min market cap ($B)</label>
        <input
          id="filter-min-cap"
          type="number"
          min="0"
          step="0.5"
          value={minMarketCapBillions}
          onChange={(e) => onMinMarketCapBillionsChange(e.target.value)}
          style={{ width: 70 }}
          placeholder = "1"
        />
      </div>
      <div className="filter-field">
        <label htmlFor="filter-min-score">Min score</label>
        <input
          id="filter-min-score"
          type="number"
          step="0.1"
          value={minScore}
          onChange={(e) => onMinScoreChange(e.target.value)}
          style={{ width: 60 }}
          placeholder="0.1"
        />
      </div>
      <div className="filter-field">
        <label htmlFor="filter-max-score">Max score</label>
        <input
          id="filter-max-score"
          type="number"
          step="0.1"
          value={maxScore}
          onChange={(e) => onMaxScoreChange(e.target.value)}
          style={{ width: 60 }}
          placeholder="0.5"
        />
      </div>
      <div className="filter-entries-badge">
        {isFetching && <span className="spinner" title="Refreshing…" />}
        {entriesCount} Entries
      </div>
    </div>
  )
}
