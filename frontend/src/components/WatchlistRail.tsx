import { useQueries } from '@tanstack/react-query'
import { api } from '../lib/api'
import { useLocalFlag } from '../hooks/useLocalFlag'
import { changeColor, formatNumber, formatPercent } from '../lib/format'
import { IconChevronDown, IconStarFilled } from './icons'

type Props = {
  tickers: string[]
  selected: string
  onSelect: (ticker: string) => void
}

export function WatchlistRail({ tickers, selected, onSelect }: Props) {
  const [collapsed, toggleCollapsed] = useLocalFlag('watchlist.collapsed', false)

  const queries = useQueries({
    queries: tickers.map((t) => ({
      queryKey: ['quote', t],
      queryFn: () => api.quote(t),
      refetchInterval: 20_000,
      staleTime: 15_000,
    })),
  })

  return (
    <aside
      className={`hidden shrink-0 flex-col border-r border-line bg-bg-raised/30 transition-[width] duration-200 md:flex ${
        collapsed ? 'w-[52px]' : 'w-[208px]'
      }`}
    >
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-line px-2">
        {!collapsed && (
          <h2 className="flex min-w-0 items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-ink-mute">
            <IconStarFilled className="h-3 w-3 shrink-0 text-amber-flag" />
            Watchlist
            <span className="tabular text-ink-faint">{tickers.length}</span>
          </h2>
        )}
        <button
          type="button"
          onClick={toggleCollapsed}
          aria-expanded={!collapsed}
          aria-label={collapsed ? 'Expand watchlist' : 'Collapse watchlist'}
          title={collapsed ? 'Expand watchlist' : 'Collapse watchlist'}
          className={`flex h-6 w-6 items-center justify-center rounded text-ink-faint transition-colors hover:bg-bg-hover hover:text-ink ${
            collapsed ? 'mx-auto' : ''
          }`}
        >
          <IconChevronDown
            className={`h-3.5 w-3.5 transition-transform duration-200 ${
              collapsed ? '-rotate-90' : 'rotate-90'
            }`}
          />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto">
        {tickers.map((t, i) => {
          const q = queries[i]?.data
          const change = q?.change_percent ?? 0
          const isActive = t === selected
          const tone = changeColor(change)

          // Collapsed rail keeps the symbol and the direction colour — enough
          // to scan and click, without the price columns.
          if (collapsed) {
            return (
              <button
                key={t}
                onClick={() => onSelect(t)}
                title={`${t} ${q ? formatNumber(q.price) : ''} ${q ? formatPercent(change) : ''}`}
                className={`flex w-full flex-col items-center gap-0.5 border-l-2 py-1.5 transition-colors ${
                  isActive
                    ? 'border-brand bg-brand/5'
                    : 'border-transparent hover:bg-bg-hover/50'
                }`}
              >
                <span className="font-mono text-[10.5px] font-semibold text-ink-bright">
                  {t.slice(0, 4)}
                </span>
                <span className={`h-1 w-1 rounded-full ${change >= 0 ? 'bg-bull' : 'bg-bear'}`} />
              </button>
            )
          }

          return (
            <button
              key={t}
              onClick={() => onSelect(t)}
              className={`flex w-full items-center justify-between gap-2 border-l-2 px-2 py-1.5 text-left transition-colors ${
                isActive
                  ? 'border-brand bg-brand/5'
                  : 'border-transparent hover:bg-bg-hover/50'
              }`}
            >
              <span className="truncate font-mono text-[11.5px] font-semibold text-ink-bright">
                {t}
              </span>
              <span className="flex shrink-0 flex-col items-end leading-tight">
                <span className="tabular font-mono text-[11px] text-ink">
                  {q ? formatNumber(q.price) : '—'}
                </span>
                <span className={`tabular font-mono text-[10px] ${tone}`}>
                  {q ? formatPercent(change) : '—'}
                </span>
              </span>
            </button>
          )
        })}

        {tickers.length === 0 && !collapsed && (
          <div className="px-2 py-6 text-center text-[11px] text-ink-faint">
            Pin a ticker to track it
          </div>
        )}
      </div>
    </aside>
  )
}
