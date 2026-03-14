import { useMemo, useState } from 'react'
import { useSearchTicker } from '../hooks/useStockData'

type Props = {
  value: string
  onSelectTicker: (ticker: string) => void
}

export function StockSearch({ value, onSelectTicker }: Props) {
  const [query, setQuery] = useState(value)
  const debouncedQuery = useMemo(() => query.trim(), [query])
  const { data = [] } = useSearchTicker(debouncedQuery)

  return (
    <div className="rounded-xl border border-slate-700 bg-slate-900 p-4">
      <label className="mb-2 block text-sm font-semibold text-slate-300">Ticker Search</label>
      <input
        className="w-full rounded-md border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 outline-none focus:border-blue-500"
        placeholder="Try AAPL, SPY, TSLA..."
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="mt-3 flex flex-wrap gap-2">
        {data.slice(0, 8).map((item) => (
          <button
            key={item.ticker}
            className="rounded bg-blue-600 px-2 py-1 text-xs font-medium text-white hover:bg-blue-500"
            onClick={() => onSelectTicker(item.ticker)}
          >
            {item.ticker}
          </button>
        ))}
      </div>
    </div>
  )
}
