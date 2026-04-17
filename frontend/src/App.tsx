import { useEffect, useState } from 'react'
import { TopBar } from './components/TopBar'
import { TickerHeader } from './components/TickerHeader'
import { PriceChart } from './components/PriceChart'
import { StatsGrid } from './components/StatsGrid'
import { IdentifierPanel } from './components/IdentifierPanel'
import { SignalsList } from './components/SignalsList'
import { QuickTools } from './components/QuickTools'
import { AboutPanel } from './components/AboutPanel'
import { WatchlistRail } from './components/WatchlistRail'
import { DEFAULT_RANGE } from './lib/ranges'
import type { RangeSpec } from './types'
import { useHistory, useQuote, useSignals } from './hooks/useTickerData'
import { useRecent } from './hooks/useRecent'
import { usePinned } from './hooks/usePinned'

function App() {
  const [ticker, setTicker] = useState<string>('AAPL')
  const [range, setRange] = useState<RangeSpec>(DEFAULT_RANGE)

  const { push: pushRecent } = useRecent()
  const { pinned, toggle, isPinned } = usePinned()

  const { data: quote, isLoading: quoteLoading } = useQuote(ticker)
  const { data: candles, isLoading: historyLoading } = useHistory(ticker, range)
  const { data: signals, isLoading: signalsLoading } = useSignals(ticker)

  useEffect(() => {
    if (ticker) pushRecent(ticker)
  }, [ticker, pushRecent])

  useEffect(() => {
    document.title = quote
      ? `${ticker} ${quote.price.toFixed(2)} · ttrader`
      : `${ticker} · ttrader`
  }, [ticker, quote])

  return (
    <div className="flex min-h-screen flex-col bg-bg text-ink">
      <TopBar onSelectTicker={setTicker} />

      <div className="flex flex-1">
        <WatchlistRail tickers={pinned} selected={ticker} onSelect={setTicker} />

        <main className="flex min-w-0 flex-1 flex-col">
          <TickerHeader
            ticker={ticker}
            quote={quote}
            isLoading={quoteLoading}
            isPinned={isPinned(ticker)}
            onTogglePin={() => toggle(ticker)}
          />

          <div className="grid flex-1 gap-4 p-4 sm:px-6 xl:grid-cols-[minmax(0,1fr)_340px]">
            <div className="flex flex-col gap-4">
              <div className="overflow-hidden rounded-lg border border-line bg-bg-raised/40">
                <PriceChart
                  candles={candles ?? []}
                  isLoading={historyLoading}
                  range={range}
                  onChangeRange={setRange}
                />
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <StatsGrid quote={quote} candles={candles ?? []} />
                <AboutPanel ticker={ticker} />
              </div>
            </div>

            <aside className="flex flex-col gap-4">
              <IdentifierPanel ticker={ticker} />
              <SignalsList signals={signals ?? []} isLoading={signalsLoading} />
              <QuickTools />
            </aside>
          </div>

          <footer className="border-t border-line px-6 py-3 text-[11px] text-ink-faint">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                Market data for reference · auto-refreshes every 15s ·{' '}
                <span className="tabular">{new Date().getFullYear()}</span> ttrader
              </div>
              <div className="flex items-center gap-3">
                <span>API: <span className="text-ink-mute">/api</span></span>
                <span className="flex items-center gap-1">
                  <span className="relative flex h-1.5 w-1.5">
                    <span className="absolute inset-0 rounded-full bg-bull opacity-60 animate-pulse-dot" />
                    <span className="relative h-full w-full rounded-full bg-bull" />
                  </span>
                  Connected
                </span>
              </div>
            </div>
          </footer>
        </main>
      </div>
    </div>
  )
}

export default App
