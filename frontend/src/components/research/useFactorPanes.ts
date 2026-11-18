import { useEffect, useRef, type RefObject } from 'react'
import { HistogramSeries, LineSeries, type IChartApi, type ISeriesApi, type UTCTimestamp } from 'lightweight-charts'
import type { Factors, ResearchBar } from '../../types/journal'

type FactorSeries = ISeriesApi<'Line'> | ISeriesApi<'Histogram'>

export function useFactorPanes(chartRef: RefObject<IChartApi | null>, bars: ResearchBar[] | undefined,
  rsi: boolean, macd: boolean) {
  const active = useRef(new Map<keyof Factors, FactorSeries>())
  useEffect(() => {
    const chart = chartRef.current
    if (!chart || (!rsi && !macd)) return
    const series = active.current
    const chartExists = () => chartRef.current === chart
    function line(field: keyof Factors, title: string, color: string, pane: number) {
      if (chart) series.set(field, chart.addSeries(LineSeries, {title, color, lineWidth: 1, priceLineVisible: false}, pane))
    }
    if (rsi) {
      line('rsi', 'RSI 14', '#a78bfa', 1)
      chart.panes()[1].setStretchFactor(0.35)
    }
    if (macd) {
      const pane = rsi ? 2 : 1
      series.set('histogram', chart.addSeries(HistogramSeries, {title: 'Histogram', color: '#64748b', priceLineVisible: false}, pane))
      line('macd', 'MACD', '#60a5fa', pane)
      line('signal', 'Signal', '#fbbf24', pane)
      chart.panes()[pane].setStretchFactor(0.4)
    }
    return () => {
      if (chartExists()) for (const item of series.values()) chart.removeSeries(item)
      series.clear()
    }
  }, [chartRef, rsi, macd])

  useEffect(() => {
    for (const [field, series] of active.current) {
      series.setData((bars ?? []).map(bar => {
        const time = Math.floor(Date.parse(bar.timestamp) / 1000) as UTCTimestamp
        const value = bar.factors[field]
        return value === null ? {time} : {time, value}
      }))
    }
  }, [bars, rsi, macd])
}
