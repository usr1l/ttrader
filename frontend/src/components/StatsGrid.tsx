import { useMemo } from 'react'
import type { PriceCandle, Quote } from '../types'
import { formatCompact, formatNumber, formatPercent } from '../lib/format'

type Props = {
  quote?: Quote
  candles: PriceCandle[]
}

export function StatsGrid({ quote, candles }: Props) {
  const stats = useMemo(() => computeStats(quote, candles), [quote, candles])

  return (
    <>
      <dl className="grid grid-cols-3 divide-x divide-y divide-line sm:grid-cols-4 lg:grid-cols-5">
        {stats.map((s) => (
          <div
            key={s.label}
            className="flex flex-col justify-between gap-0.5 px-2.5 py-1.5 first:border-t-0"
          >
            <dt className="text-[10.5px] uppercase tracking-wider text-ink-faint">
              {s.label}
            </dt>
            <dd
              className={`tabular font-mono text-[13px] font-medium ${
                s.tone ?? 'text-ink-bright'
              }`}
            >
              {s.value}
            </dd>
          </div>
        ))}
      </dl>
    </>
  )
}

function computeStats(
  quote: Quote | undefined,
  candles: PriceCandle[],
): { label: string; value: string; tone?: string }[] {
  if (candles.length === 0 && !quote) {
    return [
      { label: 'Open', value: '—' },
      { label: 'Prev close', value: '—' },
      { label: 'Day high', value: '—' },
      { label: 'Day low', value: '—' },
      { label: 'Volume', value: '—' },
      { label: 'VWAP', value: '—' },
      { label: '52W high', value: '—' },
      { label: '52W low', value: '—' },
      { label: 'Avg vol', value: '—' },
      { label: 'Range %', value: '—' },
    ]
  }

  const sorted = [...candles].sort(
    (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
  )

  const today = sorted[sorted.length - 1]
  const dayHigh = today?.high ?? 0
  const dayLow = today?.low ?? 0
  const latestTime = today ? new Date(today.timestamp).getTime() : 0
  const yearAgo = latestTime - 365 * 24 * 60 * 60 * 1000
  const trailingYear = sorted.filter(
    (c) => new Date(c.timestamp).getTime() >= yearAgo,
  )
  const high52 = trailingYear.length
    ? Math.max(...trailingYear.map((c) => c.high))
    : dayHigh
  const low52 = trailingYear.length
    ? Math.min(...trailingYear.map((c) => c.low))
    : dayLow
  const totalVol = trailingYear.reduce((sum, c) => sum + (c.volume ?? 0), 0)
  const avgVol = trailingYear.length > 0 ? totalVol / trailingYear.length : 0
  const vwap =
    trailingYear.length > 0
      ? trailingYear.reduce(
          (sum, c) => sum + ((c.high + c.low + c.close) / 3) * c.volume,
          0,
        ) / Math.max(totalVol, 1)
      : 0
  const rangePct =
    today && today.open > 0 ? ((dayHigh - dayLow) / today.open) * 100 : 0

  return [
    { label: 'Open', value: formatNumber(today?.open ?? 0) },
    { label: 'Prev close', value: formatNumber(quote?.previous_close ?? 0) },
    { label: 'Day high', value: formatNumber(dayHigh), tone: 'text-bull' },
    { label: 'Day low', value: formatNumber(dayLow), tone: 'text-bear' },
    { label: 'Volume', value: formatCompact(quote?.volume ?? totalVol) },
    { label: 'VWAP', value: formatNumber(vwap) },
    { label: '52W high*', value: formatNumber(high52) },
    { label: '52W low*', value: formatNumber(low52) },
    { label: 'Avg vol', value: formatCompact(avgVol) },
    { label: 'Range', value: formatPercent(rangePct) },
  ]
}
