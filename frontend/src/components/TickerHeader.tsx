import { useEffect, useRef, useState } from 'react'
import type { Quote } from '../types'
import {
  changeColor,
  formatCompact,
  formatNumber,
  formatPercent,
  formatSigned,
  formatTime,
} from '../lib/format'
import { IconArrowDown, IconArrowUp, IconBell, IconBookmark, IconShare, IconStar } from './icons'

type Props = {
  ticker: string
  quote?: Quote
  isLoading: boolean
  isPinned: boolean
  onTogglePin: () => void
}

// One dense row. The previous two-block layout cost ~140px above the chart for
// information that fits on a single line.
export function TickerHeader({ ticker, quote, isLoading, isPinned, onTogglePin }: Props) {
  const [flash, setFlash] = useState<'up' | 'down' | null>(null)
  const prevPrice = useRef<number | null>(null)
  const price = quote?.price

  useEffect(() => {
    if (price === undefined) return

    const previousPrice = prevPrice.current
    prevPrice.current = price

    if (previousPrice !== null && previousPrice !== price) {
      const nextFlash = price > previousPrice ? 'up' : 'down'
      const showTimer = window.setTimeout(() => setFlash(nextFlash), 0)
      const clearTimer = window.setTimeout(() => setFlash(null), 800)

      return () => {
        window.clearTimeout(showTimer)
        window.clearTimeout(clearTimer)
      }
    }
  }, [price])

  const isUp = (quote?.change ?? 0) >= 0
  const tone = changeColor(quote?.change ?? 0)

  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line bg-bg-raised/40 px-3">
      <div className="flex min-w-0 items-baseline gap-2">
        <h1 className="font-mono text-[17px] font-semibold tracking-tight text-ink-bright">
          {ticker}
        </h1>
        {quote?.exchange && <span className="hidden text-[10px] uppercase tracking-[0.12em] text-ink-faint sm:inline">
          {({ NYQ: 'NYSE', NMS: 'NASDAQ', NGM: 'NASDAQ', NCM: 'NASDAQ', PCX: 'NYSE Arca' } as Record<string, string>)[quote.exchange] ?? quote.exchange}
        </span>}
      </div>

      <div className="flex items-baseline gap-2">
        <span
          className={`tabular text-[22px] font-semibold leading-none text-ink-bright ${
            flash === 'up'
              ? 'animate-flash-green rounded px-1'
              : flash === 'down'
                ? 'animate-flash-red rounded px-1'
                : ''
          }`}
        >
          {isLoading && !quote ? (
            <span className="skeleton inline-block h-5 w-20 rounded" />
          ) : (
            formatNumber(quote?.price ?? 0, 2)
          )}
        </span>
        <span className={`flex items-center gap-1 text-[12.5px] font-semibold ${tone}`}>
          {isUp ? <IconArrowUp className="h-3 w-3" /> : <IconArrowDown className="h-3 w-3" />}
          <span className="tabular">{formatSigned(quote?.change ?? 0)}</span>
          <span className="tabular">({formatPercent(quote?.change_percent ?? 0)})</span>
        </span>
      </div>

      <div className="hidden min-w-0 items-center gap-3 overflow-hidden xl:flex">
        <Meta label="Prev" value={formatNumber(quote?.previous_close ?? 0)} />
        <Meta label="Vol" value={formatCompact(quote?.volume ?? 0)} />
        <span className="flex shrink-0 items-center gap-1 text-[10.5px] text-ink-faint">
          <span className="relative flex h-1.5 w-1.5">
            <span className="absolute inset-0 rounded-full bg-bull opacity-50 animate-pulse-dot" />
            <span className="relative h-full w-full rounded-full bg-bull" />
          </span>
          {quote ? formatTime(quote.timestamp) : '—'}
        </span>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-1">
        <IconAction
          label={isPinned ? 'Unpin' : 'Pin'}
          onClick={onTogglePin}
          active={isPinned}
        >
          {isPinned ? (
            <IconBookmark className="h-3.5 w-3.5" fill="currentColor" />
          ) : (
            <IconStar className="h-3.5 w-3.5" />
          )}
        </IconAction>
        <IconAction label="Alert">
          <IconBell className="h-3.5 w-3.5" />
        </IconAction>
        <IconAction label="Share">
          <IconShare className="h-3.5 w-3.5" />
        </IconAction>
      </div>
    </header>
  )
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <span className="flex shrink-0 items-baseline gap-1">
      <span className="text-[9.5px] uppercase tracking-[0.12em] text-ink-faint">{label}</span>
      <span className="tabular font-mono text-[11.5px] text-ink">{value}</span>
    </span>
  )
}

function IconAction({
  label,
  onClick,
  active = false,
  children,
}: {
  label: string
  onClick?: () => void
  active?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      className={`flex h-7 w-7 items-center justify-center rounded border transition-colors ${
        active
          ? 'border-amber-flag/40 bg-amber-flag/10 text-amber-flag'
          : 'border-line bg-bg-elevated/60 text-ink-faint hover:border-line-strong hover:text-ink'
      }`}
    >
      {children}
    </button>
  )
}
