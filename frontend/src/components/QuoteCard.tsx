import type { Quote } from '../types'

type Props = {
  quote?: Quote
  loading: boolean
}

export function QuoteCard({ quote, loading }: Props) {
  if (loading) {
    return <div className="rounded-xl border border-slate-700 bg-slate-900 p-4 text-sm">Loading quote...</div>
  }

  if (!quote) {
    return <div className="rounded-xl border border-slate-700 bg-slate-900 p-4 text-sm">No quote data.</div>
  }

  const positive = quote.change >= 0
  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900 p-4">
      <div className="text-sm text-slate-400">{quote.ticker}</div>
      <div className="mt-1 text-3xl font-bold text-slate-100">${quote.price.toFixed(2)}</div>
      <div className={`mt-1 text-sm ${positive ? 'text-emerald-400' : 'text-rose-400'}`}>
        {positive ? '+' : ''}
        {quote.change.toFixed(2)} ({quote.change_percent.toFixed(2)}%)
      </div>
      <div className="mt-2 text-xs text-slate-400">Volume: {quote.volume.toLocaleString()}</div>
    </div>
  )
}
