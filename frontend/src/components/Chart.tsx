import { createChart, type IChartApi, CandlestickSeries, ColorType } from 'lightweight-charts'
import { useEffect, useRef } from 'react'
import type { Candle } from '../types'

type Props = {
  data: Candle[]
}

export function Chart({ data }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<IChartApi | null>(null)

  useEffect(() => {
    if (!containerRef.current) return
    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: '#0f172a' },
        textColor: '#cbd5e1',
      },
      grid: {
        vertLines: { color: '#1e293b' },
        horzLines: { color: '#1e293b' },
      },
      width: containerRef.current.clientWidth,
      height: 380,
      rightPriceScale: { borderColor: '#334155' },
      timeScale: { borderColor: '#334155' },
    })
    chartRef.current = chart
    const series = chart.addSeries(CandlestickSeries)
    series.setData(
      data.map((candle) => ({
        time: (new Date(candle.timestamp).getTime() / 1000) as never,
        open: candle.open,
        high: candle.high,
        low: candle.low,
        close: candle.close,
      })),
    )

    const onResize = () => {
      if (containerRef.current) {
        chart.applyOptions({ width: containerRef.current.clientWidth })
      }
    }
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      chart.remove()
      chartRef.current = null
    }
  }, [data])

  return <div ref={containerRef} className="w-full" />
}
