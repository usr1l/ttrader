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
import {
  IconArrowDown,
  IconArrowUp,
  IconBell,
  IconBookmark,
  IconShare,
  IconStar,
} from './icons'

type Props = {
  ticker: string
  quote?: Quote
  isLoading: boolean
  isPinned: boolean
  onTogglePin: () => void
}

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
    <section className="border-b border-line bg-bg-raised/40 px-4 py-4 sm:px-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        {/* Identity + Price */}
        <div className="flex flex-wrap items-baseline gap-x-5 gap-y-2">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-line-strong bg-bg-elevated font-mono text-[13px] font-semibold text-ink-bright">
              {ticker.slice(0, 2)}
            </div>
            <div>
              <div className="flex items-baseline gap-2">
                <h1 className="font-mono text-2xl font-semibold tracking-tight text-ink-bright">
                  {ticker}
                </h1>
                <span className="rounded border border-line bg-bg-elevated/80 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-ink-mute">
                  NASDAQ
                </span>
                <span className="rounded border border-line bg-bg-elevated/80 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-ink-mute">
                  {quote?.ticker ? 'USD' : '—'}
                </span>
              </div>
              <div className="mt-0.5 text-[12px] text-ink-mute">
                {ticker} · Common Stock · Real-time
              </div>
            </div>
          </div>

          <div className="flex items-end gap-4">
            <div
              className={`tabular text-[38px] font-semibold leading-none text-ink-bright transition-colors ${
                flash === 'up'
                  ? 'animate-flash-green rounded px-1'
                  : flash === 'down'
                    ? 'animate-flash-red rounded px-1'
                    : ''
              }`}
            >
              {isLoading && !quote ? (
                <span className="skeleton inline-block h-9 w-32 rounded" />
              ) : (
                formatNumber(quote?.price ?? 0, 2)
              )}
            </div>
            <div className="pb-1">
              <div className={`flex items-center gap-1.5 text-[15px] font-semibold ${tone}`}>
                {isUp ? (
                  <IconArrowUp className="h-4 w-4" />
                ) : (
                  <IconArrowDown className="h-4 w-4" />
                )}
                <span className="tabular">{formatSigned(quote?.change ?? 0)}</span>
                <span className="tabular">({formatPercent(quote?.change_percent ?? 0)})</span>
              </div>
              <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-ink-mute">
                <span className="relative flex h-1.5 w-1.5">
                  <span className="absolute inset-0 rounded-full bg-bull opacity-50 animate-pulse-dot" />
                  <span className="relative rounded-full bg-bull h-full w-full" />
                </span>
                <span>
                  Live · {quote ? formatTime(quote.timestamp) : '—'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Meta chips + actions */}
        <div className="flex flex-col items-start gap-3 lg:items-end">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12px]">
            <MetaChip label="Prev close" value={formatNumber(quote?.previous_close ?? 0)} />
            <MetaChip label="Day change" value={formatSigned(quote?.change ?? 0)} tone={tone} />
            <MetaChip label="Volume" value={formatCompact(quote?.volume ?? 0)} />
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onTogglePin}
              className={`flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-[12px] font-medium transition-colors ${
                isPinned
                  ? 'border-amber-flag/40 bg-amber-flag/10 text-amber-flag hover:bg-amber-flag/20'
                  : 'border-line bg-bg-elevated/60 text-ink-mute hover:border-line-strong hover:text-ink'
              }`}
            >
              {isPinned ? (
                <IconBookmark className="h-3.5 w-3.5" fill="currentColor" />
              ) : (
                <IconStar className="h-3.5 w-3.5" />
              )}
              {isPinned ? 'Pinned' : 'Pin'}
            </button>
            <button type="button" className="flex h-8 items-center gap-1.5 rounded-md border border-line bg-bg-elevated/60 px-2.5 text-[12px] font-medium text-ink-mute transition-colors hover:border-line-strong hover:text-ink">
              <IconBell className="h-3.5 w-3.5" />
              Alert
            </button>
            <button type="button" className="flex h-8 items-center gap-1.5 rounded-md border border-line bg-bg-elevated/60 px-2.5 text-[12px] font-medium text-ink-mute transition-colors hover:border-line-strong hover:text-ink">
              <IconShare className="h-3.5 w-3.5" />
              Share
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}

function MetaChip({
  label,
  value,
  tone = 'text-ink',
}: {
  label: string
  value: string
  tone?: string
}) {
  return (
    <div className="flex items-baseline gap-1.5">
      <span className="text-[11px] uppercase tracking-wider text-ink-faint">{label}</span>
      <span className={`tabular font-mono text-[12.5px] ${tone}`}>{value}</span>
    </div>
  )
}
