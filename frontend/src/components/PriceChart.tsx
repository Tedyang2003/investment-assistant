import {
  AreaSeries,
  CandlestickSeries,
  createChart,
  HistogramSeries,
  LineSeries,
  type IChartApi,
  type ISeriesApi,
  type Time,
} from 'lightweight-charts'
import { useEffect, useRef, useState } from 'react'
import type { PriceBarOut } from '../api/types'

// Palette values mirrored from index.css - lightweight-charts renders to a
// <canvas>, which can't resolve CSS custom properties, so light/dark mode
// is detected here and the matching hex values are passed in directly.
const THEME = {
  light: {
    background: '#fcfcfb',
    text: '#52514e',
    grid: '#e1e0d9',
    border: '#c3c2b7',
    up: '#006300',
    down: '#d03b3b',
    ma10: '#eda100',
    ma50: '#4a3aa7',
  },
  dark: {
    background: '#1a1a19',
    text: '#c3c2b7',
    grid: '#2c2c2a',
    border: '#383835',
    up: '#0ca30c',
    down: '#e66767',
    ma10: '#c98500',
    ma50: '#9085e9',
  },
}

const SHORT_MA_WINDOW = 10 // mirrors persona.momentum's SHORT_WINDOW
const LONG_MA_WINDOW = 50 // mirrors persona.momentum's LONG_WINDOW

type ChartType = 'candlestick' | 'line' | 'area'
type RangePreset = '1M' | '3M' | '6M' | '1Y' | 'All'
const RANGE_PRESET_DAYS: Record<Exclude<RangePreset, 'All'>, number> = { '1M': 30, '3M': 90, '6M': 180, '1Y': 365 }

function computeSMA(closes: number[], window: number): (number | null)[] {
  return closes.map((_, i) => {
    if (i < window - 1) return null
    let sum = 0
    for (let j = i - window + 1; j <= i; j++) sum += closes[j]
    return sum / window
  })
}

interface PriceChartProps {
  data: PriceBarOut[] // newest-first, as returned by the API
}

export function PriceChart({ data }: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const mainSeriesRef = useRef<ISeriesApi<any> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const ma10SeriesRef = useRef<ISeriesApi<'Line'> | null>(null)
  const ma50SeriesRef = useRef<ISeriesApi<'Line'> | null>(null)

  const [chartType, setChartType] = useState<ChartType>('candlestick')
  const [showVolume, setShowVolume] = useState(false)
  const [showMA, setShowMA] = useState(false)
  const [rangePreset, setRangePreset] = useState<RangePreset>('All')

  const sortedAscending = [...data].reverse() // lightweight-charts requires oldest-first
  const theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? THEME.dark : THEME.light

  // Create the chart once.
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = createChart(container, {
      width: container.clientWidth,
      height: 460,
      layout: { background: { color: theme.background }, textColor: theme.text },
      grid: { vertLines: { color: theme.grid }, horzLines: { color: theme.grid } },
      timeScale: { borderColor: theme.border },
      rightPriceScale: { borderColor: theme.border },
    })
    chartRef.current = chart

    const handleResize = () => chart.applyOptions({ width: container.clientWidth })
    window.addEventListener('resize', handleResize)

    return () => {
      window.removeEventListener('resize', handleResize)
      chart.remove()
      // Disposing the chart disposes every series on it too - clear these refs
      // so the other effects don't try to remove already-destroyed series
      // (which throws) on the next mount. Matters in dev under StrictMode,
      // which mounts/unmounts/remounts once to surface exactly this kind of bug.
      chartRef.current = null
      mainSeriesRef.current = null
      volumeSeriesRef.current = null
      ma10SeriesRef.current = null
      ma50SeriesRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Rebuild the main series when its type or the underlying data changes.
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    if (mainSeriesRef.current) chart.removeSeries(mainSeriesRef.current)

    if (chartType === 'candlestick') {
      const series = chart.addSeries(CandlestickSeries, {
        upColor: theme.up,
        downColor: theme.down,
        borderVisible: false,
        wickUpColor: theme.up,
        wickDownColor: theme.down,
        priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
      })
      series.setData(
        sortedAscending.map((bar) => ({
          time: bar.date as Time,
          open: bar.open,
          high: bar.high,
          low: bar.low,
          close: bar.close,
        })),
      )
      mainSeriesRef.current = series
    } else {
      const SeriesCtor = chartType === 'line' ? LineSeries : AreaSeries
      const series = chart.addSeries(SeriesCtor, {
        color: theme.up,
        lineColor: theme.up,
        topColor: `${theme.up}33`,
        bottomColor: `${theme.up}00`,
        priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
      })
      series.setData(sortedAscending.map((bar) => ({ time: bar.date as Time, value: bar.close })))
      mainSeriesRef.current = series
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chartType, data])

  // Volume overlay, squeezed into the bottom of the same pane.
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    if (volumeSeriesRef.current) {
      chart.removeSeries(volumeSeriesRef.current)
      volumeSeriesRef.current = null
    }
    if (showVolume) {
      const series = chart.addSeries(HistogramSeries, {
        priceFormat: { type: 'volume' },
        priceScaleId: 'volume',
      })
      chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
      series.setData(
        sortedAscending.map((bar) => ({
          time: bar.date as Time,
          value: bar.volume,
          color: bar.close >= bar.open ? theme.up : theme.down,
        })),
      )
      volumeSeriesRef.current = series
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showVolume, data])

  // Moving-average overlays (10-bar / 50-bar, matching persona.momentum's own windows).
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    if (ma10SeriesRef.current) {
      chart.removeSeries(ma10SeriesRef.current)
      ma10SeriesRef.current = null
    }
    if (ma50SeriesRef.current) {
      chart.removeSeries(ma50SeriesRef.current)
      ma50SeriesRef.current = null
    }
    if (showMA) {
      const closes = sortedAscending.map((bar) => bar.close)
      const sma10 = computeSMA(closes, SHORT_MA_WINDOW)
      const sma50 = computeSMA(closes, LONG_MA_WINDOW)

      const ma10Series = chart.addSeries(LineSeries, { color: theme.ma10, lineWidth: 1, title: 'SMA 10' })
      ma10Series.setData(
        sortedAscending
          .map((bar, i) => (sma10[i] === null ? null : { time: bar.date as Time, value: sma10[i] as number }))
          .filter((point): point is { time: Time; value: number } => point !== null),
      )
      ma10SeriesRef.current = ma10Series

      const ma50Series = chart.addSeries(LineSeries, { color: theme.ma50, lineWidth: 1, title: 'SMA 50' })
      ma50Series.setData(
        sortedAscending
          .map((bar, i) => (sma50[i] === null ? null : { time: bar.date as Time, value: sma50[i] as number }))
          .filter((point): point is { time: Time; value: number } => point !== null),
      )
      ma50SeriesRef.current = ma50Series
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showMA, data])

  // Time-range preset.
  useEffect(() => {
    const chart = chartRef.current
    if (!chart || sortedAscending.length === 0) return
    if (rangePreset === 'All') {
      chart.timeScale().fitContent()
      return
    }
    const days = RANGE_PRESET_DAYS[rangePreset]
    const lastIndex = sortedAscending.length - 1
    const fromIndex = Math.max(0, lastIndex - days)
    chart.timeScale().setVisibleRange({
      from: sortedAscending[fromIndex].date as Time,
      to: sortedAscending[lastIndex].date as Time,
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rangePreset, data])

  return (
    <div>
      <div className="chart-toolbar">
        <div className="chart-toolbar-group">
          {(['candlestick', 'line', 'area'] as ChartType[]).map((type) => (
            <button
              key={type}
              className={chartType === type ? 'chart-toolbar-btn active' : 'chart-toolbar-btn'}
              onClick={() => setChartType(type)}
            >
              {type === 'candlestick' ? 'Candles' : type === 'line' ? 'Line' : 'Area'}
            </button>
          ))}
        </div>
        <div className="chart-toolbar-group">
          <label className="chart-toolbar-toggle">
            <input type="checkbox" checked={showVolume} onChange={(e) => setShowVolume(e.target.checked)} />
            Volume
          </label>
          <label className="chart-toolbar-toggle">
            <input type="checkbox" checked={showMA} onChange={(e) => setShowMA(e.target.checked)} />
            Moving averages (10/50)
          </label>
        </div>
        <div className="chart-toolbar-group">
          {(['1M', '3M', '6M', '1Y', 'All'] as RangePreset[]).map((preset) => (
            <button
              key={preset}
              className={rangePreset === preset ? 'chart-toolbar-btn active' : 'chart-toolbar-btn'}
              onClick={() => setRangePreset(preset)}
            >
              {preset}
            </button>
          ))}
        </div>
      </div>
      <div ref={containerRef} style={{ width: '100%' }} />
    </div>
  )
}
