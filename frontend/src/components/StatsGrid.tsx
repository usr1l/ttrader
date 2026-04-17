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
    <div className="rounded-lg border border-line bg-bg-raised/60">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-wider text-ink">
          Key stats
        </h3>
        <span className="text-[10px] font-medium uppercase tracking-wider text-ink-faint">
          Session
        </span>
      </div>
      <dl className="grid grid-cols-2 divide-x divide-y divide-line">
        {stats.map((s) => (
          <div
            key={s.label}
            className="flex flex-col justify-between gap-0.5 px-3 py-2.5 first:border-t-0"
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
    </div>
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
  const dayHigh = Math.max(...sorted.map((c) => c.high))
  const dayLow = Math.min(...sorted.map((c) => c.low))
  const high52 = dayHigh // Best we have given history window
  const low52 = dayLow
  const totalVol = sorted.reduce((sum, c) => sum + (c.volume ?? 0), 0)
  const avgVol = sorted.length > 0 ? totalVol / sorted.length : 0
  const vwap =
    sorted.length > 0
      ? sorted.reduce(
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
