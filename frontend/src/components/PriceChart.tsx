import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AreaSeries,
  CandlestickSeries,
  CrosshairMode,
  HistogramSeries,
  LineStyle,
  TickMarkType,
  type Time,
  createChart,
  createSeriesMarkers,
  type IChartApi,
  type IPriceLine,
  type IRange,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import type {
  CandleIntervalKey,
  CandleIntervalSpec,
  ForecastLine,
  ForecastLineStyle,
  PriceCandle,
} from '../types'
import { CandleIntervalSelect } from './CandleIntervalSelect'
import { IconActivity, IconCandle } from './icons'
import { aggregateTradingDayCandles } from '../lib/candles'
import { formatNumber } from '../lib/format'
import type { SessionCandle, SessionHistory } from '../types/research'
import { researchTime } from '../lib/research'

import type { ChartView, ChartWindow, ResearchBar } from '../types/journal'
import { useFactorPanes } from './research/useFactorPanes'

type ResearchSelection = {
  bars: ResearchBar[]
  view: ChartView
  fitOnOpen: boolean
  selected: ResearchBar | null
  onSelect: (bar: ResearchBar) => void
  onWindow: (range: ChartWindow) => void
  onMode: (mode: ChartMode) => void
}

type Props = {
  research?: ResearchSelection
  candles?: PriceCandle[]
  isLoading: boolean
  candleInterval: CandleIntervalSpec
  onChangeCandleInterval: (interval: CandleIntervalSpec) => void
  /** True while `candles` still holds the previous range's rows. */
  isStale?: boolean
  forecastLines?: ForecastLine[]
  extendedHours?: boolean
  onChangeSessionMode?: (extended: boolean) => void
  sessions?: SessionHistory
  sessionError?: unknown
}

type ChartMode = 'candle' | 'area'

const DEFAULT_VISIBLE_CANDLES = 120
const emptyCandles: PriceCandle[] = []
const emptyForecast: ForecastLine[] = []

const CHART_COLORS = {
  text: '#8b8fa0',
  textStrong: '#e8eaf0',
  grid: 'rgba(255, 255, 255, 0.04)',
  border: 'rgba(255, 255, 255, 0.08)',
  bull: '#26d4a0',
  bear: '#f0526a',
  brand: '#4f8bff',
  brandSoft: 'rgba(79, 139, 255, 0.55)',
  volumeUp: 'rgba(38, 212, 160, 0.40)',
  volumeDown: 'rgba(240, 82, 106, 0.40)',
}

export function PriceChart({
  candles = emptyCandles,
  isLoading,
  candleInterval,
  onChangeCandleInterval,
  isStale = false,
  forecastLines = emptyForecast,
  extendedHours = false,
  onChangeSessionMode,
  sessions,
  sessionError,
  research,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const priceSeriesRef = useRef<ISeriesApi<'Candlestick'> | ISeriesApi<'Area'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const forecastLineRefs = useRef<IPriceLine[]>([])
  const [tradingMode, setTradingMode] = useState<ChartMode>('candle')
  const mode = research?.view.mode ?? tradingMode
  const setMode = research?.onMode ?? setTradingMode
  const [hoverTime, setHoverTime] = useState<Time | undefined>()

  // Track the last candle interval that established an initial viewport, so
  // data refreshes and mode swaps do not reset the user's zoom/pan position.
  const lastDataTime = useRef<UTCTimestamp | null>(null)
  const lastFittedIntervalRef = useRef<CandleIntervalKey | null>(null)
  // Preserve the visible range across mode swaps so the swap doesn't jump.
  const preservedRangeRef = useRef<IRange<Time> | null>(null)

  // Build series data
  const { candleData, areaData, volumeData, byTime, last } = useMemo(() => {
    const intervalCandles: Array<PriceCandle | SessionCandle> = research?.bars ?? (extendedHours ? (sessions?.candles ?? []) : candleInterval.aggregateTradingDays
      ? aggregateTradingDayCandles(candles, candleInterval.aggregateTradingDays)
      : candles)
    const sorted = [...intervalCandles].sort(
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
      ...('session' in c && c.session !== 'regular' ? {
        color: c.session === 'overnight' ? '#c084fc' : '#60a5fa',
        borderColor: c.session === 'overnight' ? '#c084fc' : '#60a5fa',
        wickColor: c.session === 'overnight' ? '#c084fc' : '#60a5fa',
      } : {}),
    }))
    const areaData = sorted.map((c) => ({
      time: toTime(c.timestamp),
      value: c.close,
    }))
    const volumeData = sorted.filter(c => c.volume !== null).map((c) => ({
      time: toTime(c.timestamp),
      value: c.volume as number,
      color: c.close >= c.open ? CHART_COLORS.volumeUp : CHART_COLORS.volumeDown,
    }))
    return {
      byTime: new Map(sorted.map(bar => [toTime(bar.timestamp), bar])),
      candleData,
      areaData,
      volumeData,
      last: sorted[sorted.length - 1] ?? null,
    }
  }, [candles, candleInterval.aggregateTradingDays, extendedHours, sessions?.candles, research?.bars])

  // Instantiate chart once
  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const chart = createChart(container, {
      autoSize: true,
      layout: {
        background: { color: 'transparent' },
        textColor: CHART_COLORS.text,
        fontFamily:
          'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
        fontSize: 11,
        attributionLogo: false,
      },
      grid: {
        vertLines: { color: CHART_COLORS.grid, style: LineStyle.Dotted },
        horzLines: { color: CHART_COLORS.grid, style: LineStyle.Dotted },
      },
      rightPriceScale: {
        borderColor: CHART_COLORS.border,
        borderVisible: false,
        scaleMargins: { top: 0.08, bottom: 0.26 },
        entireTextOnly: true,
      },
      timeScale: {
        borderColor: CHART_COLORS.border,
        borderVisible: false,
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 0,
        barSpacing: 8,
        // The requested history is independent from the candle interval, so
        // both edges can stay bounded without exposing empty gutters.
        fixLeftEdge: true,
        fixRightEdge: true,
        // Hold the visible time range across resizes so bar spacing rescales
        // to the new width instead of the canvas revealing an empty gutter.
        lockVisibleTimeRangeOnResize: true,
      },
      crosshair: {
        mode: CrosshairMode.Magnet,
        vertLine: {
          color: 'rgba(255, 255, 255, 0.18)',
          width: 1,
          style: LineStyle.Solid,
          labelBackgroundColor: CHART_COLORS.brand,
        },
        horzLine: {
          color: 'rgba(255, 255, 255, 0.18)',
          width: 1,
          style: LineStyle.Solid,
          labelBackgroundColor: CHART_COLORS.brand,
        },
      },
      handleScroll: {
        mouseWheel: true,
        pressedMouseMove: true,
        horzTouchDrag: true,
        vertTouchDrag: false,
      },
      handleScale: {
        axisPressedMouseMove: true,
        mouseWheel: true,
        pinch: true,
      },
      kineticScroll: {
        mouse: false,
        touch: true,
      },
    })
    chartRef.current = chart

    const volume = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: '',
      color: CHART_COLORS.volumeUp,
      priceLineVisible: false,
      lastValueVisible: false,
    })
    volume.priceScale().applyOptions({
      scaleMargins: { top: 0.82, bottom: 0 },
    })
    volumeSeriesRef.current = volume

    return () => {
      chart.remove()
      chartRef.current = null
      priceSeriesRef.current = null
      volumeSeriesRef.current = null
    }
  }, [])

  // Swap price series when mode changes — preserving the visible range.
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return

    // Capture the current visible range before swapping so we can restore it.
    if (priceSeriesRef.current) {
      preservedRangeRef.current = chart.timeScale().getVisibleRange()
      clearForecastPriceLines(priceSeriesRef.current, forecastLineRefs.current)
      forecastLineRefs.current = []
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
        priceLineColor: 'rgba(255, 255, 255, 0.20)',
        priceLineStyle: LineStyle.Dotted,
        priceLineWidth: 1,
      })
      priceSeriesRef.current = s
    } else {
      const s = chart.addSeries(AreaSeries, {
        lineColor: CHART_COLORS.brand,
        topColor: 'rgba(79, 139, 255, 0.32)',
        bottomColor: 'rgba(79, 139, 255, 0.0)',
        lineWidth: 2,
        crosshairMarkerRadius: 4,
        crosshairMarkerBorderWidth: 2,
        crosshairMarkerBorderColor: CHART_COLORS.brand,
        crosshairMarkerBackgroundColor: '#0b0e12',
        priceLineVisible: true,
        priceLineColor: CHART_COLORS.brandSoft,
        priceLineStyle: LineStyle.Dotted,
        priceLineWidth: 1,
        lineType: 0,
      })
      priceSeriesRef.current = s
    }
  }, [mode])

  useFactorPanes(chartRef, research?.bars, research?.view.indicators?.includes('rsi') ?? false,
    research?.view.indicators?.includes('macd') ?? false)

  // Sync forecast price lines.
  useEffect(() => {
    const priceSeries = priceSeriesRef.current
    if (!priceSeries) return
    clearForecastPriceLines(priceSeries, forecastLineRefs.current)
    forecastLineRefs.current = forecastLines
      .filter((line) => Number.isFinite(line.price) && line.price > 0)
      .map((line) =>
        priceSeries.createPriceLine({
          price: line.price,
          color: line.color,
          lineWidth: 1,
          lineStyle: toChartLineStyle(line.style),
          axisLabelVisible: true,
          title: line.label,
        }),
      )
    return () => {
      // The chart's own unmount cleanup may have already disposed this series.
      if (chartRef.current && priceSeriesRef.current === priceSeries) {
        clearForecastPriceLines(priceSeries, forecastLineRefs.current)
      }
      forecastLineRefs.current = []
    }
  }, [forecastLines, mode])

  useEffect(() => {
    const format = (time: Time) => typeof time === 'number'
      ? new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(time * 1000))
      : typeof time === 'string' ? time : `${time.year}-${time.month}-${time.day}`
    chartRef.current?.applyOptions({
      localization: { timeFormatter: format },
      timeScale: { tickMarkFormatter: (time: Time, type: TickMarkType) => {
        if (!extendedHours || typeof time !== 'number') return null
        const intraday = type === TickMarkType.Time || type === TickMarkType.TimeWithSeconds
        // UTC midnight can still be the preceding evening in New York.
        // Format date-boundary ticks locally as well as the time ticks.
        return new Intl.DateTimeFormat('en-US', intraday
          ? { timeZone: 'America/New_York', hour: '2-digit', minute: '2-digit', hour12: false }
          : { timeZone: 'America/New_York', month: 'short', day: 'numeric' }).format(new Date(time * 1000))
      } },
    })
  }, [extendedHours])

  const fitOnOpen = research?.fitOnOpen
  // Push data into series. A candle-interval change resets the viewport to the
  // latest fixed number of candles. Refreshes preserve the user's zoom/pan.
  useEffect(() => {
    const priceSeries = priceSeriesRef.current
    const volumeSeries = volumeSeriesRef.current
    const chart = chartRef.current
    if (!priceSeries || !volumeSeries || !chart) return

    const shouldResetViewport =
      !isStale && lastFittedIntervalRef.current !== candleInterval.key

    const ts = chart.timeScale()
    const before = ts.getVisibleRange()
    const historical = before && typeof before.to === 'number' && lastDataTime.current !== null && before.to < lastDataTime.current
    lastDataTime.current = candleData.at(-1)?.time ?? null
    if (mode === 'candle') {
      ;(priceSeries as ISeriesApi<'Candlestick'>).setData(candleData)
    } else {
      ;(priceSeries as ISeriesApi<'Area'>).setData(areaData)
    }
    volumeSeries.setData(volumeData)

    if (candleData.length === 0) return
    // Placeholder rows get painted so the pane never blanks, but only the real
    // interval rows can establish its initial viewport.
    if (shouldResetViewport) {
      const lastIndex = candleData.length - 1
      const firstIndex = Math.max(0, candleData.length - DEFAULT_VISIBLE_CANDLES)
      if (fitOnOpen) ts.fitContent()
      else ts.setVisibleRange({
        from: candleData[firstIndex].time,
        to: candleData[lastIndex].time,
      })
      lastFittedIntervalRef.current = candleInterval.key
      preservedRangeRef.current = null
    } else if (preservedRangeRef.current) {
      // Restore the pre-mode-swap viewport so the swap is visually seamless.
      try {
        ts.setVisibleRange(preservedRangeRef.current)
      } catch {
        // ignore — range may be out of bounds for the new dataset
      }
      preservedRangeRef.current = null
    } else if (historical && before) {
      ts.setVisibleRange(before)
    }
  }, [mode, candleData, areaData, volumeData, candleInterval.key, isStale, fitOnOpen])

  const windowFrom = research?.view.from
  const windowTo = research?.view.to
  const firstTime = candleData[0]?.time
  const gotBars = firstTime !== undefined
  useEffect(() => {
    const chart = chartRef.current
    if (chart && gotBars && windowFrom != null && windowTo != null && windowTo >= windowFrom) {
      chart.timeScale().setVisibleRange({from: windowFrom as UTCTimestamp, to: windowTo as UTCTimestamp})
    }
  }, [windowFrom, windowTo, gotBars])

  const onWindow = research?.onWindow
  useEffect(() => {
    const chart = chartRef.current
    if (!chart || !onWindow) return
    const handleRange = (range: IRange<Time> | null) => {
      if (range && typeof range.from === 'number' && typeof range.to === 'number') {
        onWindow({from: range.from, to: range.to})
      }
    }
    const scale = chart.timeScale()
    handleRange(scale.getVisibleRange())
    scale.subscribeVisibleTimeRangeChange(handleRange)
    return () => scale.unsubscribeVisibleTimeRangeChange(handleRange)
  }, [onWindow, gotBars])

  const onSelect = research?.onSelect
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const hover: Parameters<IChartApi['subscribeCrosshairMove']>[0] = event => setHoverTime(event.time)
    const click: Parameters<IChartApi['subscribeClick']>[0] = event => {
      if (typeof event.time !== 'number' || !onSelect) return
      const bar = byTime.get(event.time)
      if (bar && 'version_id' in bar) onSelect(bar as ResearchBar)
    }
    chart.subscribeCrosshairMove(hover)
    chart.subscribeClick(click)
    return () => {
      chart.unsubscribeCrosshairMove(hover)
      chart.unsubscribeClick(click)
    }
  }, [byTime, onSelect])

  const selectionTime = research?.selected?.timestamp
  useEffect(() => {
    const series = priceSeriesRef.current
    if (!series || !selectionTime) return
    const time = Math.floor(Date.parse(selectionTime) / 1000) as UTCTimestamp
    if (!byTime.has(time)) return
    const marker = createSeriesMarkers(series, [{ time, position: 'aboveBar', color: CHART_COLORS.brand,
      shape: 'arrowDown', text: 'Selected' }])
    return () => { if (priceSeriesRef.current === series) marker.detach() }
  }, [selectionTime, byTime, mode])

  function navigate(event: React.KeyboardEvent) {
    if (!research?.bars.length || !['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter'].includes(event.key)) return
    event.preventDefault()
    const bars = research.bars
    const index = bars.findIndex(bar => bar.timestamp === selectionTime)
    let next = index < 0 ? bars.length - 1 : index
    if (event.key === 'Home') next = 0
    if (event.key === 'End') next = bars.length - 1
    if (index >= 0 && event.key === 'ArrowLeft') next = Math.max(0, index - 1)
    if (index >= 0 && event.key === 'ArrowRight') next = Math.min(bars.length - 1, index + 1)
    const scale = chartRef.current?.timeScale()
    const visible = scale?.getVisibleLogicalRange()
    if (scale && visible && (next < visible.from || next > visible.to)) {
      const width = Math.max(1, visible.to - visible.from)
      const from = Math.max(0, Math.min(next - width / 2, bars.length - 1 - width))
      scale.setVisibleLogicalRange({from, to: from + width})
    }
    research.onSelect(bars[next])
  }
  const readout = (typeof hoverTime === 'number' ? byTime.get(hoverTime) : null) ?? research?.selected ?? last
  const changeFromOpen =
    readout && readout.open ? readout.close - readout.open : null
  const changePct =
    readout && readout.open ? ((readout.close - readout.open) / readout.open) * 100 : null

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-col">
      <div className="flex h-8 shrink-0 select-none items-center justify-between gap-3 border-b border-line bg-bg-raised/40 px-2">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex shrink-0 items-center gap-0.5 rounded-md border border-line bg-bg-elevated/60 p-0.5">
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
            <div role="group" aria-label="Chart OHLCV" className="hidden min-w-0 items-center gap-3 overflow-hidden whitespace-nowrap font-mono text-[11.5px] tabular lg:flex">
              <Stat label="O" value={formatNumber(readout.open)} />
              <Stat label="H" value={formatNumber(readout.high)} tone="text-bull" />
              <Stat label="L" value={formatNumber(readout.low)} tone="text-bear" />
              <Stat label="C" value={formatNumber(readout.close)} tone="text-ink-bright" />
              <Stat label="V" value={readout.volume === null ? 'Unknown' : formatNumber(readout.volume, 0)} />
              {changeFromOpen !== null && changePct !== null && (
                <span
                  className={`tabular ${
                    changeFromOpen >= 0 ? 'text-bull' : 'text-bear'
                  }`}
                >
                  {changeFromOpen >= 0 ? '+' : ''}
                  {formatNumber(changeFromOpen)} ({changePct.toFixed(2)}%)
                </span>
              )}
            </div>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {onChangeSessionMode && <select aria-label="Chart trading sessions" value={extendedHours ? 'extended' : 'regular'} onChange={e => onChangeSessionMode(e.target.value === 'extended')} className="max-w-[140px] rounded border border-line bg-bg-elevated px-1 py-0.5 text-[10px] text-ink-mute">
            <option value="regular">Regular hours</option><option value="extended">Extended hours</option>
          </select>}
          <span className="hidden text-[9px] font-semibold uppercase tracking-[0.16em] text-ink-faint sm:inline">
            Candle
          </span>
          <CandleIntervalSelect
            value={candleInterval.key}
            onChange={onChangeCandleInterval}
          />
        </div>
      </div>

      {!research && <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-2 py-1 text-[10px] text-ink-faint">
        {sessions?.last_extended && <span className="text-brand">Last {sessions.last_extended.session.replaceAll('_', ' ')} bar: ${formatNumber(sessions.last_extended.close)} · {researchTime(sessions.last_extended.timestamp)}</span>}
        <span>Overnight: {sessions?.overnight_status === 'observed' ? 'observations available' : 'not supplied by free feed'}</span>
        {extendedHours && <span>Blue: premarket / after-hours. Purple: overnight. Axis: Eastern. Last 5 trading days.</span>}
        {!!sessionError && <span role="alert" className="text-bear">Extended-hours feed unavailable; retained observations may be stale.</span>}
      </div>}

      <div className="relative min-h-0 min-w-0 flex-1 focus-visible:outline-brand"
        role={research ? 'group' : undefined} aria-label={research ? 'Price chart, select a bar with left and right arrow keys' : undefined}
        tabIndex={research ? 0 : undefined} onKeyDown={navigate}>
        {/* Absolute, not h-full: lightweight-charts positions its canvas
            absolutely, so a container that collapses to zero height paints
            over whatever follows instead of reserving space. inset-0 pins it
            to the flex track, which always has a real size. */}
        <div ref={containerRef} className="absolute inset-0" />
        {isLoading && candleData.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center bg-bg/70 backdrop-blur-[2px]">
            <div className="flex items-center gap-2 text-[12px] text-ink-mute">
              <span className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-brand" />
              Loading chart…
            </div>
          </div>
        )}
        {isLoading && candleData.length > 0 && (
          <div className="pointer-events-none absolute right-3 top-3 flex items-center gap-1.5 rounded-md border border-line bg-bg-elevated/80 px-2 py-1 text-[10px] text-ink-mute backdrop-blur-sm">
            <span className="h-1 w-1 animate-pulse-dot rounded-full bg-brand" />
            Updating
          </div>
        )}
        {!isLoading && candleData.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="text-center">
              <div className="text-[13px] text-ink-mute">No candles for this interval</div>
              <div className="mt-1 text-[11px] text-ink-faint">Try a different candle size</div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function clearForecastPriceLines(
  series: ISeriesApi<'Candlestick'> | ISeriesApi<'Area'>,
  lines: IPriceLine[],
) {
  for (const line of lines) {
    series.removePriceLine(line)
  }
}

function toChartLineStyle(style: ForecastLineStyle): LineStyle {
  if (style === 'dashed') return LineStyle.Dashed
  if (style === 'dotted') return LineStyle.Dotted
  return LineStyle.Solid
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
      aria-label={label} aria-pressed={active}
      className={`flex items-center gap-1.5 rounded px-2 py-1 text-[11.5px] font-semibold transition-colors duration-150 ${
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
