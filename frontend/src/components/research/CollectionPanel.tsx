import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { http } from '../../lib/api'
import { journalError } from '../../lib/journalApi'

type Job = {id: number; dataset: string; interval: string; detail: string; start: string; end: string; lane: string;
  status: string; attempts: number; next_retry: string | null; lease_until: string | null; message: string}
type Coverage = {dataset: string; interval: string; first: string | null; last: string | null;
  observations: number|null; gap_count:number; counts: Record<string, number>; gaps: {start: string; end: string; detail: string; status: string}[];
  last_success: string | null; next_retry: string | null; measurement_basis?:string}
type LegacyCoverage={dataset:string;interval:string;first:string|null;last:string|null;sqlite_rows:number;parquet_rows:number;
  recorded_days:number;unreadable_partitions:string[]}

type Alias = {listing_key:string; security_key:string; exchange:string; share_class:string|null; start:string; end:string; source_url:string}
const feeds=['daily_prices','minute_prices','short_interest','short_volume','fails','options','flex','filings','fed','macro']
const parentFeed:Record<string,string>={corporate_actions:'daily_prices',company_facts:'filings',option_expirations:'options',option_deliverables:'flex'}

function ListingHistory({ticker}:{ticker:string}) {
  const path=`/research/${encodeURIComponent(ticker)}/listing-aliases`
  const cache=useQueryClient()
  const aliases=useQuery({queryKey:['listing-history',ticker],queryFn:async ()=>(await http.get<Alias[]>(path)).data})
  const record=useMutation({mutationFn:(form:FormData)=>http.post(path,{...Object.fromEntries(form),share_class:form.get('share_class')||null}),
    onSuccess:()=>Promise.all([cache.invalidateQueries({queryKey:['listing-history',ticker]}),cache.invalidateQueries({queryKey:['research-candles',ticker]})])})
  function submit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault()
    record.mutate(new FormData(event.currentTarget))
  }
  const fields={listing_key:'Listing identifier',security_key:'Security identifier',exchange:'Exchange',share_class:'Share class',
    start:'Assignment start',end:'Assignment end',source_url:'Supporting URL'}
  return <details><summary>Dated ticker assignments</summary>
    {aliases.data?.length===0 && <p>Historical listing identity is unresolved for this symbol.</p>}
    {aliases.data?.map(a=><p key={a.start}>{a.start} to {a.end} · {a.security_key} · {a.exchange} {a.share_class} · <a href={a.source_url} target="_blank" rel="noreferrer">Source</a></p>)}
    <form className="tool-form" onSubmit={submit}><fieldset>{Object.entries(fields).map(([name,label])=><label key={name}>{label}
      <input name={name} required={name!=='share_class'} type={['start','end'].includes(name)?'date':name==='source_url'?'url':'text'} /></label>)}
      <button disabled={record.isPending}>Record assignment</button></fieldset></form>
    {(aliases.error||record.error) && <p role="alert">{journalError(aliases.error||record.error)}</p>}
  </details>
}

export function CollectionPanel({ticker, start, end}: {ticker: string; start?: string|null; end?: string|null}) {
  const [dataset, setDataset] = useState('')
  const [offset, setOffset] = useState(0)
  const [status, setStatus] = useState('')
  const feed=parentFeed[dataset] ?? dataset
  const automatic=!dataset || feeds.includes(feed)
  const prefix = `/research/${encodeURIComponent(ticker)}`
  const cache = useQueryClient()
  const coverage = useQuery({queryKey: ['coverage', ticker, start, end], queryFn: async () =>
    (await http.get<{identity_status:string; listing_date:string|null; listing_source?:string|null;
      datasets:Coverage[]; legacy_cache?:LegacyCoverage[]}>(prefix + '/coverage', {params:{start,end}})).data,
    refetchInterval: 15000})
  const jobs = useQuery({queryKey: ['collection-jobs', ticker, feed, status, offset], enabled:automatic, queryFn: async () =>
    (await http.get<{jobs: Job[]; total: number}>(prefix + '/collection/jobs',
      {params:{dataset:feed || undefined, status:status || undefined, offset, limit:20}})).data, refetchInterval: 10000})
  const change = useMutation({mutationFn: async ({id, action}: {id?:number; action:string}) => {
    if (id !== undefined) await http.post(`${prefix}/collection/jobs/${id}/${action}`)
    else await http.post(prefix + '/collection/refresh', feed ? {datasets:[feed]} : {})
  }, onSuccess: () => Promise.all([cache.invalidateQueries({queryKey:['coverage', ticker]}),
    cache.invalidateQueries({queryKey:['collection-jobs', ticker]})])})
  const enroll=useMutation({mutationFn:(data:FormData)=>http.put(`/research/tracked/${encodeURIComponent(ticker)}`,{
    active:true,listing_date:data.get('date'),listing_source:data.get('source')}),
    onSuccess:()=>Promise.all([cache.invalidateQueries({queryKey:['coverage',ticker]}),
      cache.invalidateQueries({queryKey:['collection-jobs',ticker]}),cache.invalidateQueries({queryKey:['research-tracked']})])})
  const error = coverage.error ?? jobs.error ?? change.error ?? enroll.error
  return <div className="research-tools">
    <div className="tool-controls"><label>Dataset<select value={dataset} onChange={e=>{setDataset(e.target.value); setOffset(0)}}>
      <option value="">All datasets</option>{[...new Set([...feeds,...(coverage.data?.datasets.map(c=>c.dataset) ?? [])])].map(d=><option key={d}>{d}</option>)}
    </select></label>{automatic ? <button disabled={change.isPending} onClick={()=>change.mutate({action:'refresh'})}>Queue refresh</button>
      : <span>Updated through Import evidence.</span>}</div>
    {coverage.data && <p>Listing history · {coverage.data.identity_status} {coverage.data.listing_date}
      {coverage.data.listing_source && <> · <a href={coverage.data.listing_source} target="_blank" rel="noreferrer">Source</a></>}</p>}
    <details><summary>Set listing date for tracking</summary>
      <form className="tool-form" onSubmit={e=>{e.preventDefault();enroll.mutate(new FormData(e.currentTarget))}}><fieldset>
        <label>First listing date<input type="date" name="date" required /></label>
        <label>Listing date source<input type="url" name="source" required /></label>
        <button disabled={enroll.isPending}>Track using this listing date</button></fieldset></form></details>
    <ListingHistory ticker={ticker} />
    {error && <p role="alert">{journalError(error)}</p>}
    <h3>Historical coverage</h3>
    {!coverage.isLoading && !coverage.data?.datasets.length && <p>No collection history recorded.</p>}
    {coverage.data?.datasets.filter(c=>!dataset || c.dataset===dataset).map(c=><details key={c.dataset+c.interval}>
      <summary>{c.dataset} {c.interval} · {c.first ? `${c.first} to ${c.last}` : 'No verified observations'} · {c.observations == null ? 'Count unavailable' : `${c.observations} observations`}</summary>
      {c.measurement_basis && <p>Count basis · {c.measurement_basis}</p>}
      <p>Last successful import · {c.last_success ?? 'None'} · Next retry · {c.next_retry ?? 'None scheduled'}</p>
      <p>{Object.entries(c.counts).map(([k,v])=>`${k} ${v}`).join(' · ')}</p>
      {!!c.gap_count && <p>{c.gap_count} recorded gaps · showing {c.gaps.length}</p>}
      {c.gaps.map((g,i)=><p key={i}>{g.start} to {g.end} · {g.status} · {g.detail}</p>)}
    </details>)}
    {!!coverage.data?.legacy_cache?.length && <details><summary>Earlier local price and option caches</summary>
      <p>SQLite and Parquet can contain overlapping rows. Historical publication times are unverified.</p>
      {coverage.data.legacy_cache.map(c=><p key={c.dataset+c.interval}>{c.dataset} {c.interval} · {c.first} to {c.last} · {c.recorded_days} dates ·
        {' '}{c.sqlite_rows} SQLite rows · {c.parquet_rows} Parquet rows{c.unreadable_partitions.length>0 && ` · Unreadable: ${c.unreadable_partitions.join(', ')}`}</p>)}</details>}
    {automatic && <><h3>Collection jobs{feed && feed!==dataset ? ` · ${feed}` : ''}</h3>
    <label>Status<select value={status} onChange={e=>{setStatus(e.target.value); setOffset(0)}}>
      {['','queued','running','retry','pending','setup','gap','partial','failed','complete','excluded','paused','cancelled'].map(v=>
        <option key={v} value={v}>{v || 'All statuses'}</option>)}</select></label>
    {jobs.data?.jobs.map(job=><div className="tool-record" key={job.id}><strong>{job.dataset} {job.interval} · {job.status}</strong>
      <p>{job.start} to {job.end} · {job.lane} · Attempts {job.attempts} {job.detail}</p>
      {job.message && <p>{job.message}</p>}{job.next_retry && <p>Next retry · {job.next_retry}</p>}
      <div className="tool-controls">{(['complete','excluded'].includes(job.status) ? [] : ['paused','cancelled','gap','setup','partial','failed'].includes(job.status)
        ? ['resume'] : ['retry','pending'].includes(job.status) ? ['resume','pause','cancel'] : ['pause','cancel']).map(action=><button disabled={change.isPending} key={action}
          onClick={()=>change.mutate({id:job.id,action})}>{action[0].toUpperCase()+action.slice(1)}</button>)}</div>
    </div>)}
    {jobs.data && <div className="tool-controls"><button disabled={!offset} onClick={()=>setOffset(offset-20)}>Previous jobs</button>
      <span>{jobs.data.total ? offset+1 : 0} to {Math.min(offset+20,jobs.data.total)} of {jobs.data.total}</span>
      <button disabled={offset+20>=jobs.data.total} onClick={()=>setOffset(offset+20)}>Next jobs</button></div>}</>}
  </div>
}
