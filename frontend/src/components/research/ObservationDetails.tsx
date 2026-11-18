import { useRef, useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { attachmentUrl, journalApi, journalError } from '../../lib/journalApi'
import { researchTime } from '../../lib/research'
import type { ChartView, JournalDraft, JournalEntry, ResearchBar } from '../../types/journal'

export function BarEvidence({ bar, label }: {bar: ResearchBar; label: string}) {
  const facts = [
    ['Open', bar.open], ['High', bar.high], ['Low', bar.low], ['Close', bar.close], ['Volume', bar.volume],
    ['RSI (14)', bar.factors.rsi], ['MACD (12,26)', bar.factors.macd], ['Signal (9)', bar.factors.signal],
    ['Histogram', bar.factors.histogram], ['EMA (20)', bar.factors.ema20], ['ATR (14)', bar.factors.atr14],
    ['Return (%)', bar.factors.return_pct], ['60-bar drawdown (%)', bar.factors.drawdown60_pct],
    ['20-bar volatility (%)', bar.factors.volatility20_pct], ['Relative volume (20)', bar.factors.relative_volume20],
  ] as const
  return <section aria-label={label} className="bar-evidence">
    <h4>{label} · v{bar.revision}</h4>
    <p>{bar.timestamp} · {bar.interval} · {bar.session.replaceAll('_', ' ')}</p>
    <dl>{facts.filter(([, v]) => v !== undefined).map(([name, value]) => <div key={name}><dt>{name}</dt>
      <dd>{value == null ? (name === 'Volume' ? 'Unknown' : 'Warm-up') : value.toLocaleString('en-US', {maximumFractionDigits: 6})}</dd></div>)}</dl>
    {bar.volume_status === 'ambiguous_provider_zero' && <p>The provider returned zero and can substitute zero for missing volume.</p>}
    <p>{bar.source} · {bar.basis}</p>
    <p>{bar.identity}{bar.identity_source && <> · <a href={bar.identity_source} rel="noreferrer" target="_blank">Listing source</a></>}</p>
    <p>First seen {researchTime(bar.first_seen_at)}</p>
  </section>
}

function attachmentPayload(file: File): Promise<{filename: string; content_base64: string}> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error(`Could not read ${file.name}`))
    reader.onload = () => resolve({filename: file.name, content_base64: String(reader.result).split(',')[1]})
    reader.readAsDataURL(file)
  })
}

type EditorProps = {
  ticker: string
  bar: ResearchBar | null
  view: () => ChartView
  entry?: JournalEntry
  onSaved: (entry: JournalEntry) => void
  onCancel: () => void
}

export function ObservationEditor({ ticker, bar, view, entry, onSaved, onCancel }: EditorProps) {
  const [scope, setScope] = useState<JournalDraft['scope']>(entry?.scope ?? 'company')
  const [precision, setPrecision] = useState(entry?.event_at ? 'time' : 'date')
  const previousSubmit = useRef<{digest: string; id: string} | null>(null)
  const mutation = useMutation({mutationFn: async (data: FormData) => {
    const field = (name: string) => String(data.get(name) ?? '').trim()
    const draft: JournalDraft = {ticker, bar_version_id: bar?.version_id, view: view(),
      note: field('note'), category: field('category'), scope,
      related_tickers: scope === 'multi' ? field('related').toUpperCase().split(/[,\s]+/).filter(Boolean) : [],
      source_urls: field('sources').split(/\s+/).filter(Boolean)}
    if (!bar) {
      if (precision === 'date') draft.event_date = field('eventDate')
      else {
        const at = field('eventAt')
        if (!/(Z|[+-]\d{2}:\d{2})$/i.test(at) || !Number.isFinite(Date.parse(at))) {
          throw new Error('Enter the timestamp with its UTC offset, for example 2026-11-16T16:30:00-05:00.')
        }
        draft.event_at = at
      }
    }
    if (entry) draft.expected_revision = entry.revision
    const files = data.getAll('evidence').filter((f): f is File => f instanceof File && f.name !== '')
    if (files.length > 8 || files.some(file => file.size > 8 * 1024 * 1024)) {
      throw new Error('Choose up to 8 attachments of 8 MiB each.')
    }
    if (files.length) draft.attachments = await Promise.all(files.map(attachmentPayload))
    if (!entry) {
      // Persist the request identity across a retry if its complete body is unchanged.
      // crypto.randomUUID/subtle require HTTPS or loopback. The dev UI also serves LAN HTTP.
      const digest = JSON.stringify(draft)
      if (previousSubmit.current?.digest !== digest) {
        const bytes = crypto.getRandomValues(new Uint8Array(16))
        bytes[6] = (bytes[6] & 15) | 64
        bytes[8] = (bytes[8] & 63) | 128
        const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
        const id = [hex.slice(0,8), hex.slice(8,12), hex.slice(12,16), hex.slice(16,20), hex.slice(20)].join('-')
        previousSubmit.current = {digest, id}
      }
      draft.request_id = previousSubmit.current.id
    }
    return journalApi.save(draft, entry?.id)
  }, onSuccess: onSaved})

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!mutation.isPending) mutation.mutate(new FormData(event.currentTarget))
  }
  return <form className="observation-editor" onSubmit={submit}>
    <h3>{entry ? 'Edit observation' : 'Add observation'}</h3>
    {bar ? <BarEvidence label="Selected bar" bar={bar} /> : <>
      <label>Event precision<select value={precision} onChange={e => setPrecision(e.target.value)}>
        <option value="date">Date only</option><option value="time">Exact time with UTC offset</option>
      </select></label>
      {precision === 'date'
        ? <label>Event date<input name="eventDate" type="date" required defaultValue={entry?.event_date ?? ''} /></label>
        : <label>Event timestamp<input name="eventAt" required placeholder="2026-11-16T16:30:00-05:00" defaultValue={entry?.event_at ?? ''} /></label>}
    </>}
    <label>Note<textarea name="note" required rows={3} defaultValue={entry?.note} /></label>
    <label>Category<input name="category" defaultValue={entry?.category ?? 'Observation'} list="observation-categories" required /></label>
    <datalist id="observation-categories">{['Observation', 'Company event', 'Market event', 'Hypothesis', 'Counterexample'].map(c => <option key={c}>{c}</option>)}</datalist>
    <label>Scope<select value={scope} onChange={e => setScope(e.target.value as JournalDraft['scope'])}>
      <option value="company">One security</option><option value="multi">Multiple securities</option><option value="market">Market-wide</option>
    </select></label>
    {scope === 'multi' && <label>Related tickers<input required name="related" placeholder="SPY, BRK.B" defaultValue={entry?.related_tickers.join(', ')} /></label>}
    <label>Source URLs<textarea name="sources" rows={2} defaultValue={entry?.source_urls.join('\n')} /></label>
    {!entry && <label>Attachments<input name="evidence" type="file" multiple /></label>}
    <div className="journal-actions"><button className="primary" disabled={mutation.isPending}>{mutation.isPending ? 'Saving…' : 'Save observation'}</button>
      <button type="button" onClick={onCancel} disabled={mutation.isPending}>Cancel</button></div>
    {mutation.error && <p role="alert">{journalError(mutation.error)}</p>}
  </form>
}

export function SavedObservation({entry, onEdit, cutoff}: {entry: JournalEntry; onEdit: () => void; cutoff?: string | null}) {
  const correction = entry.latest_bar && entry.latest_bar.version_id !== entry.saved_bar?.version_id
    && (!cutoff || Date.parse(entry.latest_bar.first_seen_at) <= Date.parse(cutoff))
  const eventWhen = entry.event_date || entry.event_at
  const authored = new Date(entry.edited_at || entry.created_at)
  const isRetrospective = entry.event_at ? authored.getTime() > Date.parse(entry.event_at)
    : !!entry.event_date && new Intl.DateTimeFormat('en-CA', {timeZone: 'America/New_York',
      year: 'numeric', month: '2-digit', day: '2-digit'}).format(authored) > entry.event_date
  return <article className="saved-observation">
    <h3>{entry.category} · Entry #{entry.id}</h3><p>{entry.ticker} · {eventWhen} · {entry.scope}</p>
    <p className="journal-note">{entry.note}</p>
    <p>Recorded {researchTime(entry.created_at)}{entry.revision > 1 && ` · Edited ${researchTime(entry.edited_at)} · v${entry.revision}`}</p>
    {cutoff && authored.getTime() > Date.parse(cutoff)
      ? <p>Recorded after the chart cutoff</p>
      : isRetrospective && <p>Retrospective note</p>}
    {!!entry.related_tickers.length && <p>Related tickers · {entry.related_tickers.join(', ')}</p>}
    {entry.source_urls.map(url => <p key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></p>)}
    {entry.attachments.map(a => <p key={a.filename + a.sha256}><a href={attachmentUrl(a.url)} download={a.filename}>{a.filename}</a> · {a.size.toLocaleString()} bytes</p>)}
    <div className="evidence-comparison">
      {entry.saved_bar && <BarEvidence label="As saved" bar={entry.saved_bar} />}
      {correction && entry.latest_bar && <BarEvidence label={cutoff ? 'By cutoff' : 'Latest correction'} bar={entry.latest_bar} />}
    </div>
    {!cutoff && <button onClick={onEdit}>Edit observation</button>}
  </article>
}
