import { useQueries } from '@tanstack/react-query'
import { api } from '../lib/api'
import { changeColor, formatNumber, formatPercent } from '../lib/format'
import { IconStarFilled } from './icons'

type Props = {
  tickers: string[]
  selected: string
  onSelect: (ticker: string) => void
}

export function WatchlistRail({ tickers, selected, onSelect }: Props) {
  const queries = useQueries({
    queries: tickers.map((t) => ({
      queryKey: ['quote', t],
      queryFn: () => api.quote(t),
      refetchInterval: 20_000,
      staleTime: 15_000,
    })),
  })

  return (
    <aside className="hidden w-[240px] shrink-0 flex-col border-r border-line bg-bg-raised/30 lg:flex">
      <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
        <h2 className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-ink">
          <IconStarFilled className="h-3.5 w-3.5 text-amber-flag" />
          Watchlist
        </h2>
        <span className="rounded-full bg-bg-elevated px-1.5 py-0.5 text-[10px] font-medium tabular text-ink-mute">
          {tickers.length}
        </span>
      </div>
      <div className="flex-1 overflow-y-auto">
        {tickers.map((t, i) => {
          const q = queries[i]?.data
          const change = q?.change_percent ?? 0
          const isActive = t === selected
          return (
            <button
              key={t}
              onClick={() => onSelect(t)}
              className={`flex w-full items-center justify-between gap-2 border-l-2 px-3 py-2 text-left transition-colors ${
                isActive
                  ? 'border-brand bg-brand/5'
                  : 'border-transparent hover:bg-bg-hover/50'
              }`}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="font-mono text-[12.5px] font-semibold text-ink-bright">
                    {t}
                  </span>
                </div>
                <div className="truncate text-[10.5px] text-ink-faint">NASDAQ</div>
              </div>
              <div className="text-right">
                <div className="tabular font-mono text-[12px] text-ink">
                  {q ? formatNumber(q.price) : '—'}
                </div>
                <div className={`tabular font-mono text-[10.5px] ${changeColor(change)}`}>
                  {q ? formatPercent(change) : '—'}
                </div>
              </div>
            </button>
          )
        })}
        {tickers.length === 0 && (
          <div className="px-3 py-8 text-center">
            <div className="text-[12px] text-ink-mute">Watchlist is empty</div>
            <div className="mt-1 text-[11px] text-ink-faint">
              Pin a ticker from the header to track it
            </div>
          </div>
        )}
      </div>
    </aside>
  )
}
