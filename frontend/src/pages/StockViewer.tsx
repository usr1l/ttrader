import { useState } from 'react'
import { Chart } from '../components/Chart'
import { QuoteCard } from '../components/QuoteCard'
import { SignalBadge } from '../components/SignalBadge'
import { StockSearch } from '../components/StockSearch'
import { useHistory, useQuote, useSignals } from '../hooks/useStockData'

export function StockViewer() {
  const [ticker, setTicker] = useState('SPY')
  const [interval, setInterval] = useState('15m')

  const quoteQuery = useQuote(ticker)
  const historyQuery = useHistory(ticker, '1mo', interval)
  const signalsQuery = useSignals(ticker)

  return (
    <main className="mx-auto max-w-7xl p-6">
      <header className="mb-6">
        <h1 className="text-2xl font-bold text-slate-100">TTrader - Stock Viewer</h1>
        <p className="text-sm text-slate-400">
          Foundation dashboard for live signals, potential movers, and weighted strategy output.
        </p>
      </header>

      <section className="grid gap-4 md:grid-cols-3">
        <div className="md:col-span-2">
          <StockSearch value={ticker} onSelectTicker={setTicker} />
        </div>
        <QuoteCard quote={quoteQuery.data} loading={quoteQuery.isLoading} />
      </section>

      <section className="mt-4 rounded-xl border border-slate-700 bg-slate-900 p-4">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-300">Price Chart - {ticker}</h2>
          <div className="flex items-center gap-2">
            {['5m', '15m', '1h', '1d'].map((item) => (
              <button
                key={item}
                className={`rounded px-2 py-1 text-xs ${interval === item ? 'bg-blue-600 text-white' : 'bg-slate-800 text-slate-300'}`}
                onClick={() => setInterval(item)}
              >
                {item}
              </button>
            ))}
          </div>
        </div>
        {historyQuery.isLoading ? <p className="text-sm text-slate-400">Loading chart...</p> : <Chart data={historyQuery.data ?? []} />}
      </section>

      <section className="mt-4 rounded-xl border border-slate-700 bg-slate-900 p-4">
        <h2 className="mb-3 text-sm font-semibold text-slate-300">Recent Signals ({ticker})</h2>
        <div className="grid gap-2 md:grid-cols-3">
          {(signalsQuery.data ?? []).slice(0, 9).map((signal) => (
            <SignalBadge key={signal.id} signal={signal} />
          ))}
          {!signalsQuery.isLoading && (signalsQuery.data ?? []).length === 0 ? (
            <p className="text-sm text-slate-400">No signals yet. Run scanner from backend endpoint.</p>
          ) : null}
        </div>
      </section>
    </main>
  )
}
