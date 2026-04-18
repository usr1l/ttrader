import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AreaSeries,
  CandlestickSeries,
  CrosshairMode,
  HistogramSeries,
  type IRange,
  LineStyle,
  type Time,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { PriceCandle, RangeKey, RangeSpec } from '../types'
import { RANGES } from '../lib/ranges'
import { TimeframeTabs } from './TimeframeTabs'
import { IconActivity, IconCandle } from './icons'
import { formatNumber } from '../lib/format'

type Props = {
  candles: PriceCandle[]
  isLoading: boolean
  range: RangeSpec
  onChangeRange: (r: RangeSpec) => void
}

type ChartMode = 'candle' | 'area'

const CHART_COLORS = {
  bg: '#0b0e12',
  text: '#787b86',
  textStrong: '#d1d4dc',
  grid: 'rgba(255, 255, 255, 0.035)',
  border: 'rgba(255, 255, 255, 0.10)',
  bull: '#26a69a',
  bear: '#ef5350',
  brand: '#2962ff',
  volumeUp: 'rgba(38, 166, 154, 0.45)',
  volumeDown: 'rgba(239, 83, 80, 0.45)',
}

export function PriceChart({ candles, isLoading, range, onChangeRange }: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const priceSeriesRef = useRef<ISeriesApi<'Candlestick'> | ISeriesApi<'Area'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const [mode, setMode] = useState<ChartMode>('area')
  const [hover, setHover] = useState<PriceCandle | null>(null)
  // Guards the chart -> tab sync against the fitContent() pulse that fires
  // right after new data loads.
  const suppressSyncRef = useRef(false)
  const onChangeRangeRef = useRef(onChangeRange)
  const rangeKeyRef = useRef(range.key)
  useEffect(() => {
    onChangeRangeRef.current = onChangeRange
  }, [onChangeRange])
  useEffect(() => {
    rangeKeyRef.current = range.key
  }, [range.key])

  // Build series data
  const { candleData, areaData, volumeData, last } = useMemo(() => {
    const sorted = [...candles].sort(
      (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
    )
    const toTime = (ts: string) =>
      Math.floor(new Date(ts).getTime() / 1000) as UTCTimestamp
    const candleData = sorted.map((c) => ({
      time: toTime(c.timestamp),
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }))
    const areaData = sorted.map((c) => ({
      time: toTime(c.timestamp),
      value: c.close,
    }))
    const volumeData = sorted.map((c) => ({
      time: toTime(c.timestamp),
      value: c.volume,
      color: c.close >= c.open ? CHART_COLORS.volumeUp : CHART_COLORS.volumeDown,
    }))
    return {
      candleData,
      areaData,
      volumeData,
      last: sorted[sorted.length - 1] ?? null,
    }
  }, [candles])

  // Instantiate chart once
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { color: 'transparent' },
        textColor: CHART_COLORS.text,
        fontFamily: 'Inter, sans-serif',
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: CHART_COLORS.grid, style: LineStyle.Dotted },
        horzLines: { color: CHART_COLORS.grid, style: LineStyle.Dotted },
      },
      rightPriceScale: {
        borderColor: CHART_COLORS.border,
        scaleMargins: { top: 0.1, bottom: 0.28 },
      },
      timeScale: {
        borderColor: CHART_COLORS.border,
        timeVisible: true,
        secondsVisible: false,
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: {
          color: CHART_COLORS.border,
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: CHART_COLORS.brand,
        },
        horzLine: {
          color: CHART_COLORS.border,
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: CHART_COLORS.brand,
        },
      },
    })
    chartRef.current = chart

    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
      color: CHART_COLORS.volumeUp,
    })
    volume.priceScale().applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    })
    volumeSeriesRef.current = volume

    const handleVisibleRangeChange = (r: IRange<Time> | null) => {
      if (!r) return
      if (suppressSyncRef.current) {
        suppressSyncRef.current = false
        return
      }
      const from = toUnixSeconds(r.from)
      const to = toUnixSeconds(r.to)
      if (from === null || to === null || to <= from) return
      const spanDays = (to - from) / 86400
      const next = pickRangeForSpanDays(spanDays)
      if (next && next.key !== rangeKeyRef.current) {
        onChangeRangeRef.current(next)
      }
    }
    chart.timeScale().subscribeVisibleTimeRangeChange(handleVisibleRangeChange)

    return () => {
      chart.timeScale().unsubscribeVisibleTimeRangeChange(handleVisibleRangeChange)
      chart.remove()
      chartRef.current = null
      priceSeriesRef.current = null
      volumeSeriesRef.current = null
    }
  }, [])

  // Swap price series when mode changes
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    if (priceSeriesRef.current) {
      chart.removeSeries(priceSeriesRef.current)
      priceSeriesRef.current = null
    }
    if (mode === 'candle') {
      const s = chart.addSeries(CandlestickSeries, {
        upColor: CHART_COLORS.bull,
        downColor: CHART_COLORS.bear,
        borderUpColor: CHART_COLORS.bull,
        borderDownColor: CHART_COLORS.bear,
        wickUpColor: CHART_COLORS.bull,
        wickDownColor: CHART_COLORS.bear,
        priceLineVisible: true,
        priceLineColor: CHART_COLORS.border,
        priceLineStyle: LineStyle.Dotted,
      })
      priceSeriesRef.current = s
    } else {
      const s = chart.addSeries(AreaSeries, {
        lineColor: CHART_COLORS.brand,
        topColor: 'rgba(41, 98, 255, 0.28)',
        bottomColor: 'rgba(41, 98, 255, 0.0)',
        lineWidth: 2,
        priceLineVisible: true,
        priceLineColor: CHART_COLORS.brand,
        priceLineStyle: LineStyle.Dotted,
      })
      priceSeriesRef.current = s
    }
  }, [mode])

  // Push data into series whenever data or series change
  useEffect(() => {
    const priceSeries = priceSeriesRef.current
    const volumeSeries = volumeSeriesRef.current
    const chart = chartRef.current
    if (!priceSeries || !volumeSeries || !chart) return

    if (mode === 'candle') {
      ;(priceSeries as ISeriesApi<'Candlestick'>).setData(candleData)
    } else {
      ;(priceSeries as ISeriesApi<'Area'>).setData(areaData)
    }
    volumeSeries.setData(volumeData)
    suppressSyncRef.current = true
    chart.timeScale().fitContent()
  }, [mode, candleData, areaData, volumeData])

  // Crosshair hover read-out
  useEffect(() => {
    const chart = chartRef.current
    const priceSeries = priceSeriesRef.current
    if (!chart || !priceSeries) return
    const handler = (param: Parameters<Parameters<IChartApi['subscribeCrosshairMove']>[0]>[0]) => {
      if (!param.time || !param.seriesData) {
        setHover(null)
        return
      }
      const bar = param.seriesData.get(priceSeries)
      if (!bar) {
        setHover(null)
        return
      }
      // Find matching candle by time
      const t = Math.floor(new Date().getTime() / 1000)
      // Ignore t — we use bar itself
      void t
      if ('open' in bar) {
        setHover({
          timestamp: new Date((param.time as number) * 1000).toISOString(),
          open: (bar as { open: number }).open,
          high: (bar as { high: number }).high,
          low: (bar as { low: number }).low,
          close: (bar as { close: number }).close,
          volume: 0,
        })
      } else if ('value' in bar) {
        const close = (bar as { value: number }).value
        setHover({
          timestamp: new Date((param.time as number) * 1000).toISOString(),
          open: close,
          high: close,
          low: close,
          close,
          volume: 0,
        })
      }
    }
    chart.subscribeCrosshairMove(handler)
    return () => chart.unsubscribeCrosshairMove(handler)
  }, [mode])

  const readout = hover ?? (last as PriceCandle | null)

  return (
    <div className="flex flex-col">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-bg-raised/40 px-3 py-2.5">
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-0.5 rounded-md border border-line bg-bg-elevated/60 p-0.5">
            <ChartModeButton
              label="Area"
              active={mode === 'area'}
              onClick={() => setMode('area')}
              icon={<IconActivity className="h-3.5 w-3.5" />}
            />
            <ChartModeButton
              label="Candles"
              active={mode === 'candle'}
              onClick={() => setMode('candle')}
              icon={<IconCandle className="h-3.5 w-3.5" />}
            />
          </div>
          {readout && (
            <div className="hidden items-center gap-3 font-mono text-[11.5px] tabular sm:flex">
              <Stat label="O" value={formatNumber(readout.open)} />
              <Stat label="H" value={formatNumber(readout.high)} tone="text-bull" />
              <Stat label="L" value={formatNumber(readout.low)} tone="text-bear" />
              <Stat label="C" value={formatNumber(readout.close)} tone="text-ink-bright" />
            </div>
          )}
        </div>
        <TimeframeTabs
          value={range.key as RangeKey}
          onChange={onChangeRange}
        />
      </div>

      <div className="relative">
        <div ref={containerRef} className="h-[520px] w-full" />
        {isLoading && candles.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center bg-bg/70 backdrop-blur-[2px]">
            <div className="text-[12px] text-ink-mute">Loading chart…</div>
          </div>
        )}
        {!isLoading && candles.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-center">
              <div className="text-[13px] text-ink-mute">No data for this range</div>
              <div className="mt-1 text-[11px] text-ink-faint">Try a different timeframe</div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function toUnixSeconds(time: Time): number | null {
  if (typeof time === 'number') return time
  if (typeof time === 'string') {
    const millis = Date.parse(`${time}T00:00:00Z`)
    return Number.isFinite(millis) ? millis / 1000 : null
  }
  if (
    typeof time === 'object' &&
    time !== null &&
    typeof time.year === 'number' &&
    typeof time.month === 'number' &&
    typeof time.day === 'number'
  ) {
    return Date.UTC(time.year, time.month - 1, time.day) / 1000
  }
  return null
}

function rangeDaysForKey(key: RangeKey, now: Date = new Date()): number {
  switch (key) {
    case '1D':
      return 1
    case '5D':
      return 5
    case '1M':
      return 30
    case '3M':
      return 90
    case '6M':
      return 180
    case 'YTD': {
      const startOfYear = Date.UTC(now.getUTCFullYear(), 0, 1)
      const today = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate())
      return Math.max(1, (today - startOfYear) / 86400000 + 1)
    }
    case '1Y':
      return 365
    case '5Y':
      return 1825
  }
}

function pickRangeForSpanDays(days: number, now: Date = new Date()): RangeSpec | null {
  if (!Number.isFinite(days) || days <= 0) return null
  let best: RangeSpec | null = null
  let bestErr = Infinity
  for (const r of RANGES) {
    const err = Math.abs(Math.log(rangeDaysForKey(r.key, now)) - Math.log(days))
    if (err < bestErr) {
      bestErr = err
      best = r
    }
  }
  return best
}

function Stat({
  label,
  value,
  tone = 'text-ink',
}: {
  label: string
  value: string
  tone?: string
}) {
  return (
    <div className="flex items-baseline gap-1">
      <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-faint">
        {label}
      </span>
      <span className={`tabular ${tone}`}>{value}</span>
    </div>
  )
}

function ChartModeButton({
  label,
  active,
  onClick,
  icon,
}: {
  label: string
  active: boolean
  onClick: () => void
  icon: React.ReactNode
}) {
  return (
    <button
      onClick={onClick}
      className={`flex items-center gap-1.5 rounded px-2 py-1 text-[11.5px] font-semibold transition-colors ${
        active
          ? 'bg-brand/15 text-brand'
          : 'text-ink-mute hover:bg-bg-hover hover:text-ink'
      }`}
    >
      {icon}
      {label}
    </button>
  )
}
