import { useState } from 'react'
import { TickerHeader } from './components/TickerHeader'
import { PriceChart } from './components/PriceChart'
import { ResearchWorkspace } from './components/research/ResearchWorkspace'
import { ResizableSplit } from './components/ResizableSplit'
import { SignalsList } from './components/SignalsList'
import { DevPanel } from './components/DevPanel'
import { DecisionPanel } from './components/DecisionPanel'
import { WatchlistRail } from './components/WatchlistRail'
import { TabbedPanel, PanelTag } from './components/Panel'
import { CANDLE_INTERVALS, DEFAULT_CANDLE_INTERVAL, STATS_HISTORY } from './lib/candleIntervals'
import { statusTone } from './lib/format'
import type { CandleIntervalSpec } from './types'
import { useHistory, useQuote, useSignals } from './hooks/useTickerData'
import { useForecast, useTrainingRun } from './hooks/useForecast'
import { usePinned } from './hooks/usePinned'
import { useSessionHistory } from './hooks/useResearch'

export function TradingDesk({ ticker, setTicker }: { ticker: string; setTicker: (ticker: string) => void }) {
  const [candleInterval, setCandleInterval] = useState<CandleIntervalSpec>(
    DEFAULT_CANDLE_INTERVAL,
  )
  const [extendedHours, setExtendedHours] = useState(false)
  const intraday = ['1m', '2m', '5m', '15m', '30m', '1h'].includes(candleInterval.key)
  const sessions = useSessionHistory(ticker, intraday ? candleInterval.interval : '5m')

  function changeCandleInterval(interval: CandleIntervalSpec) {
    setCandleInterval(interval)
    if (!['1m', '2m', '5m', '15m', '30m', '1h'].includes(interval.key)) setExtendedHours(false)
  }

  function changeSessionMode(extended: boolean) {
    setExtendedHours(extended)
    if (extended && !intraday) setCandleInterval(CANDLE_INTERVALS.find(x => x.key === '5m') as CandleIntervalSpec)
  }

  const { pinned, toggle, isPinned } = usePinned()

  const { data: quote, isLoading: quoteLoading } = useQuote(ticker)
  const {
    data: candles,
    isFetching: historyFetching,
    isPlaceholderData: historyIsStale,
  } = useHistory(ticker, candleInterval)
  const { data: statsCandles } = useHistory(ticker, STATS_HISTORY)
  const { data: signals, isLoading: signalsLoading } = useSignals(ticker)
  const { data: forecast, isLoading: forecastLoading } = useForecast(ticker)
  const training = useTrainingRun(ticker)

  const modelStatus = forecast?.model_status.status ?? 'no_model'

  return (
      <div className="flex min-h-0 flex-1">
        <WatchlistRail tickers={pinned} selected={ticker} onSelect={setTicker} />

        <main className="flex min-h-0 min-w-0 flex-1 flex-col">
          <TickerHeader
            ticker={ticker}
            quote={quote}
            isLoading={quoteLoading}
            isPinned={isPinned(ticker)}
            onTogglePin={() => toggle(ticker)}
          />

          <div className="min-h-0 flex-1 overflow-y-auto p-2 md:overflow-hidden">
            <ResizableSplit direction="row" storageKey="ttrader.layout.decision" label="Resize Decision panel" initial={0.74} minFirst={360} minSecond={240}>
            <ResizableSplit direction="column" storageKey="ttrader.layout.research" label="Resize chart and research panels" initial={0.62} minFirst={140} minSecond={100}>
              {/* Definite height in both modes: an explicit box below md
                  (where the work area scrolls), a flex track above it. The
                  chart cannot size itself against an auto-height parent. */}
              <div className="h-full min-h-0 overflow-hidden rounded-md border border-line bg-bg-raised/40 shadow-inset">
                <PriceChart
                  key={`${ticker}-${extendedHours}`}
                  candles={candles ?? []}
                  isLoading={extendedHours ? sessions.isFetching : historyFetching}
                  isStale={extendedHours ? false : historyIsStale}
                  candleInterval={candleInterval}
                  onChangeCandleInterval={changeCandleInterval}
                  forecastLines={forecast?.lines ?? []}
                  extendedHours={extendedHours}
                  onChangeSessionMode={changeSessionMode}
                  sessions={sessions.data}
                  sessionError={sessions.error}
                />
              </div>

              <ResearchWorkspace key={ticker} ticker={ticker} quote={quote} candles={statsCandles ?? []} />
            </ResizableSplit>

            <TabbedPanel
              className="h-full min-h-0"
              tabs={[
                {
                  key: 'decision',
                  label: 'Decision',
                  meta: (
                    <PanelTag tone={statusTone(modelStatus)}>
                      {modelStatus.replace('_', ' ')}
                    </PanelTag>
                  ),
                  content: (
                    <DecisionPanel
                      ticker={ticker}
                      forecast={forecast}
                      isLoading={forecastLoading}
                      trainingRun={training.run}
                      isTraining={training.isStarting || training.isPolling}
                      onStartTraining={training.start}
                    />
                  ),
                },
                {
                  key: 'signals',
                  label: 'Signals',
                  meta: <PanelTag>{signals?.length ?? 0}</PanelTag>,
                  content: (
                    <SignalsList signals={signals ?? []} isLoading={signalsLoading} />
                  ),
                },
                {
                  key: 'dev',
                  label: 'Dev',
                  meta: <PanelTag>Triggers</PanelTag>,
                  content: <DevPanel ticker={ticker} />,
                },
              ]}
            />
            </ResizableSplit>
          </div>

          <footer className="flex h-6 shrink-0 items-center justify-between border-t border-line px-3 text-[10px] text-ink-faint">
            <span>Snapshots · source delays vary</span>
            <span className="flex items-center gap-1.5">
              <span className="relative flex h-1 w-1">
                <span className="absolute inset-0 rounded-full bg-bull opacity-60 animate-pulse-dot" />
                <span className="relative h-full w-full rounded-full bg-bull" />
              </span>
              {quote ? 'Quote received' : quoteLoading ? 'Fetching quote' : 'Quote unavailable'}
            </span>
          </footer>
        </main>
      </div>
  )
}
