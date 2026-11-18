import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearch } from '../hooks/useTickerData'
import { useRecent } from '../hooks/useRecent'
import { IconClose, IconClock, IconSearch, IconTrendUp } from './icons'

type Props = {
  onSelect: (ticker: string) => void
}

const TRENDING = ['AAPL', 'NVDA', 'MSFT', 'TSLA', 'SPY', 'META', 'GOOGL', 'AMZN']

export function SearchCommand({ onSelect }: Props) {
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  const { recent } = useRecent()

  const { data: results, isFetching } = useSearch(query)

  // Suggestions to render when there is no query yet
  const suggestions = useMemo(() => {
    const recentRows = recent.map((t) => ({
      ticker: t,
      name: '',
      exchange: '',
      currency: 'USD',
      _kind: 'recent' as const,
    }))
    const trendingRows = TRENDING.filter((t) => !recent.includes(t)).map((t) => ({
      ticker: t,
      name: '',
      exchange: '',
      currency: 'USD',
      _kind: 'trending' as const,
    }))
    return [...recentRows, ...trendingRows]
  }, [recent])

  const rows = query.trim() ? (results ?? []) : suggestions
  const activeIndex = rows.length === 0 ? 0 : Math.min(active, rows.length - 1)

  // Open with Cmd/Ctrl+K. Close with Esc.
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setOpen(true)
      }
      if (e.key === '/' && !open && !document.activeElement?.closest('input, textarea, select, [contenteditable=true]')) {
        e.preventDefault()
        setOpen(true)
      }
      if (e.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open])

  useEffect(() => {
    if (!open) return

    const timeoutId = window.setTimeout(() => inputRef.current?.focus(), 10)
    return () => window.clearTimeout(timeoutId)
  }, [open])

  function pick(ticker: string) {
    onSelect(ticker.toUpperCase())
    setQuery('')
    setActive(0)
    setOpen(false)
  }

  function handleKey(e: React.KeyboardEvent<HTMLInputElement>) {
    if (rows.length === 0) {
      if (e.key === 'Enter' && query.trim()) {
        e.preventDefault()
        pick(query.trim().toUpperCase())
      }
      return
    }

    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((i) => Math.min(i + 1, rows.length - 1))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((i) => Math.max(i - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const choice = rows[activeIndex]
      if (choice) pick(choice.ticker)
      else if (query.trim()) pick(query.trim().toUpperCase())
    }
  }

  return (
    <>
      <button
        onClick={() => {
          setActive(0)
          setOpen(true)
        }}
        className="group flex h-9 w-full items-center gap-2.5 rounded-md border border-line bg-bg-raised/60 px-3 text-ink-mute transition-colors hover:border-line-strong hover:bg-bg-elevated/80 sm:w-[380px]"
      >
        <IconSearch className="h-[15px] w-[15px] text-ink-mute" />
        <span className="flex-1 text-left text-[13px] group-hover:text-ink">
          Search ticker, company…
        </span>
        <span className="kbd hidden sm:inline-flex">⌘K</span>
      </button>

      {open && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 px-4 pt-[12vh] backdrop-blur-sm"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setQuery('')
              setActive(0)
              setOpen(false)
            }
          }}
        >
          <div className="w-full max-w-[620px] overflow-hidden rounded-xl border border-line-strong bg-bg-raised shadow-pop animate-fade-in">
            <div className="flex items-center gap-3 border-b border-line px-4 py-3">
              <IconSearch className="h-4 w-4 text-ink-mute" />
              <input
                ref={inputRef}
                value={query}
                onChange={(e) => {
                  setActive(0)
                  setQuery(e.target.value)
                }}
                onKeyDown={handleKey}
                placeholder="Search ticker symbol or company name…"
                className="flex-1 bg-transparent text-[15px] text-ink-bright placeholder:text-ink-faint focus:outline-none"
              />
              {query && (
                <button
                  onClick={() => {
                    setActive(0)
                    setQuery('')
                  }}
                  className="rounded p-1 text-ink-mute hover:bg-bg-hover hover:text-ink"
                >
                  <IconClose className="h-4 w-4" />
                </button>
              )}
              <span className="kbd">ESC</span>
            </div>

            <div className="max-h-[52vh] overflow-y-auto py-2">
              {!query.trim() && (
                <div className="flex items-center gap-1.5 px-4 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wider text-ink-faint">
                  {recent.length > 0 ? (
                    <>
                      <IconClock className="h-3 w-3" /> Recent
                    </>
                  ) : (
                    <>
                      <IconTrendUp className="h-3 w-3" /> Trending
                    </>
                  )}
                </div>
              )}

              {rows.length === 0 && query.trim() && !isFetching && (
                <div className="px-4 py-10 text-center text-[13px] text-ink-mute">
                  No matches for <span className="text-ink">{query}</span>
                </div>
              )}

              {rows.length === 0 && isFetching && (
                <div className="space-y-2 px-3 py-3">
                  {[0, 1, 2].map((i) => (
                    <div key={i} className="skeleton h-10 rounded-md" />
                  ))}
                </div>
              )}

              {rows.map((row, i) => {
                const isActive = i === activeIndex
                const kind = (row as { _kind?: string })._kind
                return (
                  <button
                    key={`${row.ticker}-${i}`}
                    onMouseEnter={() => setActive(i)}
                    onClick={() => pick(row.ticker)}
                    className={`flex w-full items-center gap-3 px-4 py-2.5 text-left transition-colors ${
                      isActive ? 'bg-bg-hover' : ''
                    }`}
                  >
                    <div
                      className={`flex h-7 w-7 items-center justify-center rounded-md border text-[10.5px] font-semibold ${
                        kind === 'recent'
                          ? 'border-line bg-bg-elevated text-ink-mute'
                          : kind === 'trending'
                            ? 'border-brand/30 bg-brand/10 text-brand'
                            : 'border-line bg-bg-elevated text-ink'
                      }`}
                    >
                      {kind === 'recent' ? (
                        <IconClock className="h-3.5 w-3.5" />
                      ) : kind === 'trending' ? (
                        <IconTrendUp className="h-3.5 w-3.5" />
                      ) : (
                        row.ticker.slice(0, 2)
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-baseline gap-2">
                        <span className="font-mono text-[13px] font-semibold tracking-wide text-ink-bright">
                          {row.ticker}
                        </span>
                        {row.exchange && (
                          <span className="text-2xs uppercase tracking-wider text-ink-faint">
                            {row.exchange}
                          </span>
                        )}
                      </div>
                      {row.name && (
                        <div className="truncate text-[12px] text-ink-mute">{row.name}</div>
                      )}
                    </div>
                    <span className="text-2xs text-ink-faint">
                      {isActive ? '↵' : ''}
                    </span>
                  </button>
                )
              })}
            </div>

            <div className="flex items-center justify-between border-t border-line bg-bg-elevated/60 px-4 py-2 text-2xs text-ink-faint">
              <div className="flex items-center gap-3">
                <span className="flex items-center gap-1">
                  <span className="kbd">↑</span>
                  <span className="kbd">↓</span>
                  navigate
                </span>
                <span className="flex items-center gap-1">
                  <span className="kbd">↵</span> select
                </span>
              </div>
              <span>Press <span className="kbd">⌘K</span> anytime</span>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
