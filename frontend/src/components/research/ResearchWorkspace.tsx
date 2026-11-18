import { useState } from 'react'
import type { PriceCandle, Quote } from '../../types'
import { useHistory } from '../../hooks/useTickerData'
import { STATS_HISTORY } from '../../lib/candleIntervals'
import { marketComparison, relativeVolume, wilderRsi } from '../../lib/research'
import { IdentifierPanel } from '../IdentifierPanel'
import { StatsGrid } from '../StatsGrid'
import { FailsPanel } from './FailsPanel'
import { OptionsActivityPanel } from './OptionsActivityPanel'
import { ShortActivityPanel } from './ShortActivityPanel'
import { Metric, ResearchError } from './ResearchShared'
import { value } from './formatting'

const tabs = ['Overview', 'Short activity', 'Fails', 'Options', 'Identifiers'] as const
type Tab = typeof tabs[number]

export function ResearchWorkspace({ ticker, quote, candles }: { ticker: string; quote: Quote | undefined; candles: PriceCandle[] }) {
  const [tab, setTab] = useState<Tab>('Overview')
  return <section className="flex h-full min-h-0 flex-col overflow-hidden rounded-md border border-line bg-bg-raised/60" aria-label={`${ticker} research`}>
    <div role="tablist" aria-label="Research views" className="flex h-9 shrink-0 items-center gap-1 overflow-x-auto border-b border-line px-2">
      {tabs.map(name => <button role="tab" id={`research-tab-${name.replaceAll(' ', '-')}`} aria-controls="research-body" aria-selected={name === tab} key={name} onClick={() => setTab(name)} className={`shrink-0 rounded px-2 py-1 text-[11px] ${tab === name ? 'bg-brand/15 text-brand' : 'text-ink-faint hover:text-ink'}`}>{name}</button>)}
    </div>
    <div role="tabpanel" id="research-body" aria-labelledby={`research-tab-${tab.replaceAll(' ', '-')}`} className="min-h-0 flex-1 overflow-y-auto">
      {tab === 'Overview' && <Overview ticker={ticker} quote={quote} candles={candles} />}
      {tab === 'Short activity' && <ShortActivityPanel ticker={ticker} />}
      {tab === 'Fails' && <FailsPanel ticker={ticker} />}
      {tab === 'Options' && <OptionsActivityPanel ticker={ticker} />}
      {tab === 'Identifiers' && <IdentifierPanel ticker={ticker} />}
    </div>
  </section>
}

function Overview({ ticker, quote, candles }: { ticker: string; quote: Quote | undefined; candles: PriceCandle[] }) {
  const spy = useHistory('SPY', STATS_HISTORY)
  const comparison = marketComparison(candles, spy.data ?? [])
  return <div className="p-3">
    <div className="mb-2 grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Metric label={`${ticker} Wilder RSI(14)`}>{value(wilderRsi(candles), 1)}</Metric>
      <Metric label="SPY Wilder RSI(14)">{value(wilderRsi(spy.data ?? []), 1)}</Metric>
      <Metric label={`${ticker} volume / prior 20 sessions`}>{value(relativeVolume(candles), 2)}x</Metric>
      <Metric label="SPY volume / prior 20 sessions">{value(relativeVolume(spy.data ?? []), 2)}x</Metric>
    </div>
    <ResearchError error={spy.error} />
    {comparison && <p className="text-[11px] text-ink-mute">{comparison.start} to {comparison.date}: {ticker} {value(comparison.equityReturn, 2)}%, SPY {value(comparison.spyReturn, 2)}%. Daily-return correlation: {value(comparison.correlation, 2)} across {comparison.sessions} shared sessions.</p>}
    <p className="my-2 text-[10px] text-ink-faint">Price returns exclude distributions. Relative volume excludes the latest session from its average; the latest session may be incomplete. Indicators describe observations and do not establish an edge.</p>
    <StatsGrid quote={quote} candles={candles} />
  </div>
}
