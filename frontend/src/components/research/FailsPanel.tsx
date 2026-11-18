import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { useFails, useFailsImport, usePublicRefresh } from '../../hooks/useResearch'
import { researchApi } from '../../lib/researchApi'
import { HistoryBars, Metric, ResearchError, Sources } from './ResearchShared'
import { actionClass, selectClass, value } from './formatting'

export function FailsPanel({ ticker, publicBy }: { ticker: string; publicBy?: string | null }) {
  const [cusip, setCusip] = useState<string>()
  const [counting, setCounting] = useState<'calendar' | 'sessions'>('calendar')
  const [offset, setOffset] = useState(35)
  const query = useFails(ticker, cusip, publicBy)
  const refresh = usePublicRefresh(ticker, ['fails'])
  const upload = useFailsImport(ticker)
  const data = query.data
  const latest = data?.records.at(-1)
  const study = useMutation({ mutationFn: (params: { cusip: string | null; counting: 'calendar' | 'sessions'; offset: number }) =>
    researchApi.analyze(ticker, params.cusip, params.counting, params.offset) })
  const result = study.data
  const resultMatches = study.variables?.cusip === data?.selected_cusip && study.variables?.offset === offset && study.variables?.counting === counting
  const failures = refresh.data?.results.filter(r => r.status === 'error') ?? []
  return <div className="space-y-2 p-3">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="text-[11px] text-ink-mute">SEC outstanding fails by settlement date</span>
      {!publicBy && <div className="flex gap-2">
        <button className={actionClass} disabled={refresh.isPending || upload.isPending} onClick={() => { study.reset(); refresh.mutate() }}>{refresh.isPending ? 'Refreshing...' : 'Refresh SEC'}</button>
        <label className={`${actionClass} cursor-pointer`}>{upload.isPending ? 'Importing...' : 'Import SEC ZIP'}
          <input aria-label="Import original SEC fails ZIP or text file" className="sr-only" type="file" accept=".zip,.txt" disabled={upload.isPending || refresh.isPending} onChange={event => {
            const file = event.target.files?.[0]
            if (file) { study.reset(); upload.mutate(file) }
            event.target.value = ''
          }} />
        </label>
      </div>}
    </div>
    <ResearchError error={query.error ?? (!publicBy && (refresh.error ?? upload.error))} />
    {!publicBy && failures.length > 0 && <p role="alert" className="text-[11px] text-bear">SEC download unavailable. Use an original SEC ZIP; details appear under Sources.</p>}
    {!publicBy && upload.isSuccess && <p className="text-[11px] text-ink-mute">Imported {upload.data.results[0]?.rows ?? 0} matching {ticker} observations. Manual import is recorded in the source history.</p>}
    {query.isLoading && <p className="text-[11px] text-ink-faint">Loading stored balances...</p>}
    {data && data.records.length === 0 && <p className="text-[11px] text-ink-faint">
      {publicBy ? 'No matching fail balance was available by this cutoff.' : 'No matching fail balances stored.'}
      {' '}The balance is unknown.
      {!publicBy && <> <a className="text-brand" href="https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data" target="_blank" rel="noreferrer">Download original files from SEC</a>.</>}
    </p>}
    {(data?.cusips.length ?? 0) > 0 && <label className="flex items-center gap-2 text-[11px] text-ink-faint">Security CUSIP
      <select className={selectClass} value={data?.selected_cusip ?? ''} onChange={e => { setCusip(e.target.value); study.reset() }}>
        {data?.cusips.map(id => <option key={id}>{id}</option>)}
      </select>
    </label>}
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Metric label={`Outstanding balance (${latest?.settlement_date ?? 'no report'})`}>{value(latest?.quantity)}</Metric>
      <Metric label="Change from prior observation">{value(latest?.change)}</Metric>
      <Metric label={publicBy ? 'Percentile among prior observations' : 'Retrospective percentile within loaded data'}>
        {publicBy && latest?.baseline_count === 0 ? 'Needs one prior observation' : value(latest?.percentile, 1)}
      </Metric>
      <Metric label="Loaded observations">{data?.records.length ?? 0}</Metric>
    </div>
    <HistoryBars label="Outstanding fail balance; observations are not additive" points={(data?.records ?? []).map(p => ({ date: p.settlement_date, value: p.quantity }))} />
    <p className="text-[10px] text-ink-faint">Balances reveal neither the age of individual fails nor proof of naked short selling.</p>
    {!publicBy && <div className="border-t border-line pt-2">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <span className="text-ink-mute">Retrospective event study</span>
        <label>Offset <input aria-label="Research offset" className={`${selectClass} w-16`} type="number" min={0} max={252} value={offset} onChange={e => setOffset(Math.max(0, Math.min(252, Number(e.target.value))))} /></label>
        <select aria-label="Offset counting convention" className={selectClass} value={counting} onChange={e => setCounting(e.target.value as 'calendar' | 'sessions')}><option value="calendar">Calendar days</option><option value="sessions">Trading sessions</option></select>
        <button className={actionClass} disabled={!latest || study.isPending || refresh.isPending || upload.isPending} onClick={() => study.mutate({ cusip: data?.selected_cusip ?? null, counting, offset })}>{study.isPending ? 'Analyzing...' : 'Analyze vs SPY'}</button>
      </div>
      <p className="mt-1 text-[10px] text-ink-faint">Top-decile loaded balances; five-session returns after the offset. C+35 is a hypothesis, not a settlement deadline. Overlapping events are not independent.</p>
      <ResearchError error={study.error} />
      {result && resultMatches && <div className="mt-2 space-y-1 text-[11px]">
        <div>{result.events.length} eligible events. Mean excess return: {value(result.mean_excess_return_pct, 2)}%. Baseline: {value(result.baseline_mean_excess_return_pct, 2)}% across {result.baseline_count} sessions.</div>
        {result.events.slice(-5).map(e => <p key={e.settlement_date} className="font-mono text-[10px] text-ink-faint">{e.settlement_date} → {e.anchor_date}: {ticker} {value(e.ticker_return_pct, 2)}%, SPY {value(e.spy_return_pct, 2)}%</p>)}
        <details className="text-[10px] text-ink-faint"><summary>Method and limits</summary>{result.notes.map(note => <p key={note}>{note}</p>)}</details>
      </div>}
    </div>}
    {data && <Sources sources={data.sources} notes={data.notes} />}
  </div>
}
