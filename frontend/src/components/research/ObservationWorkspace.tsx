import { useCallback, useRef, useState, type FormEvent } from 'react'
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { PriceChart } from '../PriceChart'
import { CANDLE_INTERVALS, DEFAULT_CANDLE_INTERVAL } from '../../lib/candleIntervals'
import type { CandleIntervalSpec } from '../../types'
import { journalApi, journalError } from '../../lib/journalApi'
import type { ChartView, ChartWindow, JournalEntry, ResearchBar } from '../../types/journal'
import { BarEvidence, ObservationEditor, SavedObservation } from './ObservationDetails'
import { ShortActivityPanel } from './ShortActivityPanel'
import { FailsPanel } from './FailsPanel'
import { CollectionPanel } from './CollectionPanel'
import { EvidencePanel } from './EvidencePanel'
import { ReviewPanel, DigestPanel } from './ReviewPanel'
import { InvestigationPanel } from './InvestigationPanel'
import { ImportPanel } from './ImportPanel'
import './ObservationWorkspace.css'

function initialHistoryPeriod(interval: CandleIntervalSpec, extended = false) {
  if (extended) return '5d'
  return interval.period === 'max' ? '1y' : interval.period
}

const defaultView: ChartView = {interval: DEFAULT_CANDLE_INTERVAL.key, period: initialHistoryPeriod(DEFAULT_CANDLE_INTERVAL),
  session: 'regular', mode: 'candle', indicators: []}
const intraday = ['1m', '2m', '5m', '15m', '30m', '1h']
const emptyBars: ResearchBar[] = []
type Tab = 'Chart' | 'Timeline' | 'Details'
type Props = {
  ticker: string
  initialEntry: JournalEntry | null
  onOpenRelated: (entry: JournalEntry) => void
  onTicker: (ticker: string) => void
}

function restoredView(entry: JournalEntry, cutoff?: string | null): ChartView {
  return {...entry.view, as_of: cutoff ?? entry.view.as_of, listing_id: entry.listing_id}
}

const formatDay = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/New_York',
  year: 'numeric', month: '2-digit', day: '2-digit'})

function exchangeDate(timestamp?: number | string | null) {
  if (timestamp == null) return undefined
  return formatDay.format(typeof timestamp === 'string' ? Date.parse(timestamp) : timestamp * 1000)
}

function ChartFilters({view, apply}: {view: ChartView; apply: (changes: Partial<ChartView>) => void}) {
  const [historical, setHistorical] = useState(!!view.as_of)
  const [invalid, setInvalid] = useState('')
  const localValue = view.as_of ? new Date(view.as_of) : null
  const localInput = localValue && new Date(localValue.getTime() - localValue.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    const start = String(data.get('start') || '')
    const end = String(data.get('end') || '')
    if (start && end && start > end) { setInvalid('Start date must precede end date.'); return }
    setInvalid('')
    const cutoff = data.get('cutoff')
    apply({start: start || null, end: end || null, as_of: historical && cutoff ? new Date(String(cutoff)).toISOString() : null})
  }
  return <details className="chart-filters">
    <summary>Range and data cutoff</summary>
    <form onSubmit={submit}>
      <label>Start date<input type="date" name="start" defaultValue={view.start ?? ''} /></label>
      <label>End date<input type="date" name="end" defaultValue={view.end ?? ''} /></label>
      <label>Data view<select value={historical ? 'as-of' : 'latest'} onChange={e => setHistorical(e.target.value === 'as-of')}>
        <option value="latest">Latest corrected</option><option value="as-of">Public by this time</option>
      </select></label>
      {historical && <label>Cutoff ({Intl.DateTimeFormat().resolvedOptions().timeZone})<input type="datetime-local" name="cutoff" required defaultValue={localInput || ''} /></label>}
      <button>Apply</button>{invalid && <span role="alert">{invalid}</span>}
    </form>
  </details>
}

export function ObservationWorkspace({ticker, onTicker, initialEntry, onOpenRelated}: Props) {
  const [view, setView] = useState<ChartView>(initialEntry ? restoredView(initialEntry) : defaultView)
  const [selected, setSelected] = useState<ResearchBar | null>(initialEntry?.saved_bar ?? null)
  const [entry, setEntry] = useState<JournalEntry | null>(initialEntry)
  const [editor, setEditor] = useState<'new' | 'edit' | null>(null)
  const [expanded,setExpanded] = useState(false)
  const openById = useMutation({mutationFn: (id: number) => journalApi.entry(id), onSuccess: row => open(row)})
  const [report, setReport] = useState('Timeline')
  const [investigationId,setInvestigationId] = useState<number|null>(null)
  const [tab, setTab] = useState<Tab>(initialEntry ? 'Details' : 'Chart')
  const [viewport, setViewport] = useState({reset: 0, fit: false})
  const chartRange = useRef<ChartWindow | null>(null)
  const queryClient = useQueryClient()
  const {period, interval, session, start, end, as_of} = view
  const spec = CANDLE_INTERVALS.find(item => item.key === interval) ?? DEFAULT_CANDLE_INTERVAL
  const initialPeriod = initialHistoryPeriod(spec, session === 'extended')
  const candleParams = {period, interval, session, start: start ?? exchangeDate(view.from),
    end: end ?? exchangeDate(view.to), as_of, listing_id: view.listing_id}
  const prices = useQuery({queryKey: ['research-candles', ticker, candleParams],
    queryFn: () => journalApi.candles(ticker, candleParams), refetchInterval: as_of ? false : 60000,
    placeholderData: period === 'max' ? () => queryClient.getQueryData<Awaited<ReturnType<typeof journalApi.candles>>>(
      ['research-candles', ticker, {...candleParams, period: initialPeriod}]) : undefined})
  const timeline = useInfiniteQuery({queryKey: ['journal', ticker, as_of ?? null],
    initialPageParam: 0, queryFn: ({pageParam}) => journalApi.timeline(ticker, as_of, pageParam, 50),
    getNextPageParam: (page, pages) => page.length === 50 ? pages.length * 50 : undefined,
    refetchInterval: 60000})
  const entries = timeline.data?.pages.flat()
  const tracked = useQuery({queryKey: ['research-tracked'], queryFn: journalApi.tracked})
  const tracking = useMutation({mutationFn: (active: boolean) => journalApi.track(ticker, active),
    onSuccess: () => queryClient.invalidateQueries({queryKey: ['research-tracked']})})
  const active = tracked.data?.some(row => row.ticker === ticker && row.active) ?? false
  const bars = prices.data?.candles ?? emptyBars
  const nearLeft = bars[Math.min(4, bars.length - 1)]?.timestamp
  const canExtend = period !== 'max' && !start && !end && view.from == null && view.to == null
  const rememberRange = useCallback((range: ChartWindow) => {
    chartRange.current = range
    if (canExtend && nearLeft && range.from <= Date.parse(nearLeft) / 1000) {
      setView(current => ({...current, period: 'max'}))
    }
  }, [canExtend, nearLeft])

  function resetZoom(fit: boolean) {
    if (fit) setView(current => ({...current, start: null, end: null, from: null, to: null, period: 'max'}))
    else setView(current => ({...current, from: null, to: null}))
    chartRange.current = null
    setViewport(current => ({reset: current.reset + 1, fit}))
  }
  const chartVersion = entry?.saved_bar && bars.find(bar => bar.timestamp === entry.saved_bar?.timestamp)?.version_id
  const retrospective = !!(entry && as_of && Date.parse(entry.edited_at || entry.created_at) > Date.parse(as_of))
  const details = useQuery({queryKey: ['journal-entry', entry?.id, as_of ?? null, chartVersion],
    queryFn: () => journalApi.entry(entry!.id, as_of), enabled: !!entry && !retrospective, refetchInterval: as_of ? false : 60000})
  const displayed = details.data && entry && details.data.revision >= entry.revision ? details.data : entry

  function changeView(changes: Partial<ChartView>) {
    setViewport(current => ({reset: current.reset + 1, fit: !!(changes.start || changes.end)}))
    setView(current => ({...current, listing_id: null, from: null, to: null, ...changes}))
    setSelected(null)
    setEntry(null)
    setEditor(null)
    chartRange.current = null
    setTab('Chart')
    if (changes.as_of && ['Inbox', 'Import evidence', 'Weekly digest', 'Collection'].includes(report)) setReport('Timeline')
  }
  function selectBar(bar: ResearchBar) {
    if (editor) return
    setSelected(bar)
    setEntry(null)
    setEditor(null)
  }
  function open(row: JournalEntry) {
    if (row.ticker !== ticker) { onOpenRelated({...row, view: restoredView(row, as_of)}); return }
    setReport('Timeline')
    setExpanded(false)
    setEntry(row)
    setSelected(row.saved_bar)
    setView(restoredView(row, as_of))
    chartRange.current = row.view.from != null && row.view.to != null ? {from: row.view.from, to: row.view.to} : null
    setEditor(null)
    setViewport(current => ({reset: current.reset + 1, fit: false}))
    setTab('Details')
  }
  function startForm(manual: boolean) {
    setExpanded(false)
    if (manual) setSelected(null)
    setEntry(null)
    setEditor('new')
    setTab('Details')
  }
  function afterSave(saved: JournalEntry) {
    queryClient.invalidateQueries({queryKey: ['journal']})
    open(saved)
  }
  function toggleIndicator(indicator: string) {
    setView(current => {
      const indicators = current.indicators ?? []
      return {...current, indicators: indicators.includes(indicator) ? indicators.filter(i => i !== indicator) : [...indicators, indicator]}
    })
  }
  const chartKey = [ticker, interval, session, start, end, as_of, viewport.reset].join('|')
  return <main className="observation-workspace" data-tab={tab} data-expanded={expanded} data-inspecting={!!(selected || entry || editor)}>
    <aside className="tracked-securities" aria-label="Tracked securities">
      <h2>Tracked securities</h2>
      {tracked.error && <p role="alert">{journalError(tracked.error)}</p>}
      {tracked.data?.map(row => <button key={row.ticker} onClick={() => onTicker(row.ticker)} aria-current={row.ticker === ticker}>
        {row.ticker}{!row.active && ' · Paused'}</button>)}
      {tracked.data?.length === 0 && <p>Track a security to add it here.</p>}
    </aside>
    <section className="journal-body" aria-label={`${ticker} research journal`}>
      <header className="journal-header"><h1>{ticker}</h1>
        <button disabled={tracked.isLoading || tracking.isPending || !!tracked.error} onClick={() => tracking.mutate(!active)}>
          {active ? 'Pause tracking' : 'Track security'}</button>
        {tracking.error && <span role="alert">{journalError(tracking.error)}</span>}
        <button className="manual-event" onClick={() => startForm(true)}>Add dated event</button>
      </header>
      <nav className="journal-mobile-nav" aria-label="Research panels">{(['Chart', 'Timeline', 'Details'] as const).map(name =>
        <button aria-pressed={name === tab} key={name} onClick={() => setTab(name)}>{name}</button>)}</nav>
      <div className="journal-content">
        <section className="journal-chart" aria-label="Chart">
          <div className="chart-controls">
            <ChartFilters key={chartKey} view={view} apply={changeView} />
            <label><input type="checkbox" checked={view.indicators?.includes('rsi') ?? false} onChange={() => toggleIndicator('rsi')} /> RSI (14)</label>
            <label><input type="checkbox" checked={view.indicators?.includes('macd') ?? false} onChange={() => toggleIndicator('macd')} /> MACD (12,26,9)</label>
          </div>
          {as_of && <p className="chart-notice">Public by {as_of}</p>}
          {prices.error && <p role="alert">{journalError(prices.error)}</p>}
          {(prices.data?.notes ?? []).map(note => <p key={note} className="chart-notice">{note}</p>)}
          <div className="journal-chart-canvas"><PriceChart key={chartKey} isLoading={prices.isFetching} isStale={prices.isPlaceholderData}
            candleInterval={spec} onChangeCandleInterval={s => {
              const extended = session === 'extended' && intraday.includes(s.key)
              changeView({interval: s.key, period: initialHistoryPeriod(s, extended),
                session: extended ? 'extended' : 'regular'})
            }}
            extendedHours={session === 'extended'} onChangeSessionMode={extended => {
              const next = extended && !intraday.includes(interval) ? '5m' : interval
              changeView({session: extended ? 'extended' : 'regular', interval: next,
                period: initialHistoryPeriod(spec, extended)})
            }}
            research={{bars, view, selected, fitOnOpen: viewport.fit, onSelect: selectBar, onWindow: rememberRange,
              onMode: mode => setView(current => ({...current, mode}))}} /></div>
          <div className="chart-history-tools" role="group" aria-label="Chart history">
            <button onClick={() => resetZoom(true)}>All history</button>
            <button onClick={() => resetZoom(false)} disabled={!bars.length}>Recent bars</button>
            {bars.length > 0 && <span>Loaded {exchangeDate(bars[0].timestamp)} to {exchangeDate(bars[bars.length - 1].timestamp)}</span>}
            {period === 'max' && prices.isFetching && (prices.isPlaceholderData || !prices.data) &&
              <span role="status">Loading older bars…</span>}
          </div>
        </section>
        <section className="journal-timeline" aria-label="Timeline">
          <div className="timeline-heading"><h2>{report}</h2>
            <select aria-label="Research history panel" value={report} onChange={e => setReport(e.target.value)}>
              {['Timeline', 'Short activity', 'Fails', 'Evidence', 'Investigations', ...(as_of ? [] : ['Collection','Import evidence','Inbox','Weekly digest'])].map(item => <option key={item}>{item}</option>)}
            </select><button className="expand-tool" aria-pressed={expanded} onClick={()=>setExpanded(!expanded)}>
              {expanded ? 'Show chart' : 'Expand panel'}</button></div>
          {openById.error && <p role="alert">{journalError(openById.error)}</p>}
          {report === 'Collection' && <CollectionPanel ticker={ticker} start={start} end={end} />}
          {report === 'Evidence' && <EvidencePanel key={chartKey} ticker={ticker} start={start} end={end} asOf={as_of} />}
          {report === 'Import evidence' && <ImportPanel ticker={ticker} />}
          {report === 'Inbox' && <ReviewPanel ticker={ticker} onEntry={openById.mutate} />}
          {report === 'Weekly digest' && <DigestPanel ticker={ticker} onEntry={openById.mutate}
            onInvestigation={id=>{setInvestigationId(id);setReport('Investigations')}} />}
          {report === 'Investigations' && <InvestigationPanel key={as_of ?? 'latest'} ticker={ticker} asOf={as_of} initialId={investigationId} />}
          {report === 'Short activity' && <ShortActivityPanel key={as_of} ticker={ticker} publicBy={as_of} />}
          {report === 'Fails' && <FailsPanel key={as_of} ticker={ticker} publicBy={as_of} />}
          {report === 'Timeline' && <>
          {timeline.isLoading && <p>Loading observations…</p>}
          {timeline.error && <p role="alert">{journalError(timeline.error)}</p>}
          {entries?.length === 0 && <p>No observations for this security.</p>}
          {entries?.map(row => <button className="timeline-entry" key={row.id} onClick={() => open(row)} aria-current={entry?.id === row.id}>
            <time>{row.event_date || row.event_at}</time><span>{row.category}</span><strong>{row.note}</strong></button>)}
          {timeline.hasNextPage && <button disabled={timeline.isFetchingNextPage} onClick={() => timeline.fetchNextPage()}>Load older observations</button>}
          </>}
        </section>
        <aside className="journal-details" aria-label="Details"><div className="timeline-heading"><h2>Details</h2>
          {!editor && (selected || entry) && <button onClick={() => {setEntry(null); setSelected(null); setTab('Chart')}}>Close details</button>}
          </div>
          {details.error && <p role="alert">{journalError(details.error)}</p>}
          {editor ? <ObservationEditor key={`${editor}-${selected?.version_id}-${entry?.id}`} ticker={ticker} bar={selected}
            view={() => editor === 'edit' && entry ? entry.view : {...view, ...chartRange.current}}
            entry={editor === 'edit' && entry ? entry : undefined} onSaved={afterSave} onCancel={() => setEditor(null)} />
            : displayed ? <SavedObservation entry={displayed} cutoff={as_of} onEdit={() => {setEntry(displayed); setEditor('edit')}} />
            : selected ? <><BarEvidence bar={selected} label="Selected bar" /><button className="primary" onClick={() => startForm(false)}>Add observation</button></>
            : <p>Select a chart bar or timeline entry.</p>}
        </aside>
      </div>
    </section>
  </main>
}
