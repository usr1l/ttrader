import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { http } from '../../lib/api'
import { attachmentUrl, journalError } from '../../lib/journalApi'

type Summary={eligible:number;matches:number;ordinary:number;controls:number;excluded:number;unknown:number;
  documented_examples:number;denominator:number|null;coverage_note:string;return_basis?:string}
type Definition={question:string;event_definition:string;event_type:string;tickers:string[];benchmark:string;start:string;end:string;as_of?:string|null}
type Investigation={id:number;definition:Definition;pins:{id:number;created_at:string;summary:Summary}[]}
type Row={date:string;ticker:string;group:string;move_pct:number|null;forward_return_pct:number|null;
  benchmark_return_pct:number|null;reason:string|null;bar_version_ids:number[];benchmark_version_ids:number[];
  identity_status?:string;benchmark_identity_status?:string;action_version_ids?:number[];benchmark_action_version_ids?:number[]}
type Pin={id:number;summary:Summary;rows:Row[];created_at:string;
  evidence:{entry_id:number;revision:number;stance:string;note:string;attachments:{url:string;filename:string}[]}[];
  source_evidence:{version_id:number;stance:string;dataset:string}[]}
const base='/research/investigations'

function links(text:string,kind:'entry_id'|'version_id') {
  return text.trim().split(/\n+/).filter(Boolean).map(line=>{
    const [id,stance='context']=line.trim().split(/\s+/)
    if (!/^\d+$/.test(id) || !['supports','conflicts','context'].includes(stance)) throw Error('Use one evidence ID and stance per line.')
    return {[kind]:Number(id),stance}
  })
}

function DefinitionForm({ticker,asOf,created}:{ticker:string;asOf?:string|null;created:(item:Investigation)=>void}) {
  const [kind,setKind]=useState('price_move')
  const create=useMutation({mutationFn:async (data:FormData)=>{
    const val=(k:string)=>String(data.get(k)||'').trim()
    const exclusions=val('exclusions').split(/\n+/).filter(Boolean).map(line=>{
      const match=line.match(/^(\S+)\s+(\d{4}-\d{2}-\d{2})\s+(.+)$/)
      if(!match) throw Error('Enter a ticker, ISO date and reason on each exclusion line.')
      return {ticker:match[1],date:match[2],reason:match[3]}
    })
    const request={question:val('question'),event_type:kind,event_definition:val('event_definition'),
      category:val('category')||undefined,tickers:val('tickers').split(/[,\s]+/),benchmark:val('benchmark'),
      start:val('start'),end:val('end'),horizon_sessions:Number(val('horizon')),move_pct:Number(val('move_pct')),
      direction:val('direction')||'up',event_move_pct:val('event_move_pct')?Number(val('event_move_pct')):undefined,
      source:val('source')||undefined,venue:val('venue')||undefined,condition:val('condition')||undefined,
      match_fields:JSON.parse(val('match_fields')||'{}'),as_of:asOf||undefined,evidence:links(val('evidence'),'entry_id'),
      source_evidence:links(val('source_evidence'),'version_id'),exclusions}
    return (await http.post<Investigation>(base,request,{timeout:120000})).data
  },onSuccess:created})
  function submit(e:FormEvent<HTMLFormElement>){e.preventDefault();create.mutate(new FormData(e.currentTarget))}
  return <form className="tool-form" onSubmit={submit}><fieldset disabled={create.isPending}>
    <label className="full-width">Question<input required name="question" /></label>
    <label>Event type<select value={kind} onChange={e=>setKind(e.target.value)}><option value="price_move">Price move</option>
      <option value="journal_category">Documented journal event</option><option value="source_observation">Source observation</option></select></label>
    <label>Event definition<input required name="event_definition" /></label>
    {kind==='journal_category' && <label>Journal category<input required name="category" /></label>}
    {kind==='source_observation' && <><label>Source dataset<select name="category">{['print','swap','tariff','news','social','spreadsheet'].map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Source name<input name="source" /></label><label>Venue<input name="venue" /></label><label>Condition<input name="condition" /></label>
      <label>Match values (JSON)<input name="match_fields" placeholder={'{"size":1677000}'} /></label></>}
    <label>Security universe<input name="tickers" required defaultValue={ticker} /></label><label>Benchmark<input name="benchmark" required defaultValue="SPY" /></label>
    <label>Start date<input name="start" type="date" required /></label><label>End date<input name="end" type="date" required /></label>
    <label>Outcome horizon (sessions)<input required name="horizon" type="number" min="1" max="252" defaultValue="5" /></label>
    <label>Comparable move (%)<input required name="move_pct" type="number" min="0.001" step="any" defaultValue="5" /></label>
    {kind==='price_move' && <><label>Event move (%)<input name="event_move_pct" type="number" min="0.001" step="any" defaultValue="5" /></label>
      <label>Direction<select name="direction">{['up','down','either'].map(s=><option key={s}>{s}</option>)}</select></label></>}
    <details className="full-width"><summary>Evidence and exclusions</summary>
      <label>Journal entry IDs and stances<textarea name="evidence" placeholder={'12 supports\n19 conflicts'} /></label>
      <label>Source version IDs and stances<textarea name="source_evidence" placeholder="31 context" /></label>
      <label>Excluded observations<textarea name="exclusions" placeholder="SPY 2026-01-02 reason" /></label></details>
    <button>Create and pin comparison</button></fieldset>
    {create.error && <p role="alert">{journalError(create.error)}</p>}</form>
}

const pct=(n:number|null)=>n==null?'Unavailable':n.toFixed(2)+'%'
function Comparison({inv}:{inv:Investigation}) {
  const cache=useQueryClient()
  const [pinId,setPinId]=useState(inv.pins[0]?.id)
  const [group,setGroup]=useState(''),[page,setPage]=useState(0)
  const path=`${base}/${inv.id}/pins`
  const pin=useQuery({queryKey:['investigation-pin',inv.id,pinId],enabled:!!pinId,
    queryFn:async ()=>(await http.get<Pin>(`${path}/${pinId}`)).data,staleTime:Infinity})
  const refresh=useMutation({mutationFn:async ()=>(await http.post<Pin>(path,null,{timeout:120000})).data,onSuccess:p=>{
    cache.setQueryData(['investigation-pin',inv.id,p.id],p);setPinId(p.id);setPage(0);cache.invalidateQueries({queryKey:['investigations']})
  }})
  const p=pin.data, rows=p?.rows.filter(r=>!group||r.group===group)??[]
  const error=pin.error??refresh.error
  return <section><h3>{inv.definition.question}</h3><p>{inv.definition.event_definition} · {inv.definition.tickers.join(', ')} vs {inv.definition.benchmark}</p>
    <p>{inv.definition.start} to {inv.definition.end} · {inv.definition.as_of ? `Public by ${inv.definition.as_of}` : 'Latest corrected at pin time'}</p>
    <div className="tool-controls"><label>Saved comparison<select value={pinId} onChange={e=>{setPinId(Number(e.target.value));setPage(0)}}>
      {inv.pins.map(v=><option key={v.id} value={v.id}>#{v.id} · {v.created_at}</option>)}</select></label>
      <button disabled={refresh.isPending} onClick={()=>refresh.mutate()}>Pin another comparison</button></div>
    {p && <><p>{p.summary.coverage_note}</p><p>Return basis · {p.summary.return_basis ?? 'Quoted closing prices, excluding cash distributions'}</p><p>{p.summary.eligible} eligible · {p.summary.matches} matches · {p.summary.controls} comparable moves without event · {p.summary.ordinary} ordinary · {p.summary.unknown} unknown · {p.summary.excluded} excluded</p>
      <p>Verified denominator · {p.summary.denominator ?? 'Unknown'} · Documented examples · {p.summary.documented_examples}</p>
      <details><summary>Pinned definition and evidence</summary>
        <pre>{JSON.stringify(inv.definition,null,2)}</pre>
        {p.evidence.map(e=><div key={e.entry_id+'-'+e.revision}><p>Entry #{e.entry_id} v{e.revision} · {e.stance} · {e.note}</p>
          {e.attachments.map(a=><a key={a.url} href={attachmentUrl(a.url)} download>{a.filename}</a>)}</div>)}
        {p.source_evidence.map(e=><p key={e.version_id}>{e.stance} · {e.dataset} · <a href={http.getUri({
          url:`/research/source-evidence/version/${e.version_id}`,params:{as_of:inv.definition.as_of}})} target="_blank" rel="noreferrer">Version #{e.version_id}</a></p>)}
      </details>
      <div className="tool-controls">{['csv','json'].map(format=><a key={format} href={http.getUri({url:`${path}/${p.id}/export`,params:{format}})} download>Export {format.toUpperCase()}</a>)}
        <label>Outcomes<select value={group} onChange={e=>{setGroup(e.target.value);setPage(0)}}>{['','match','control','ordinary','unknown','excluded'].map(g=><option key={g} value={g}>{g||'All'}</option>)}</select></label></div>
      {rows.slice(page*25,page*25+25).map(r=><details key={r.ticker+r.date}><summary>{r.date} · {r.ticker} · {r.group} · {pct(r.forward_return_pct)}</summary>
        <p>Initial move {pct(r.move_pct)} · Forward return {pct(r.forward_return_pct)} · Benchmark {pct(r.benchmark_return_pct)}</p>
        {r.reason && <p>{r.reason}</p>}
        {r.identity_status && <p>Security identity · {r.identity_status.replaceAll('_',' ')} · Benchmark identity · {r.benchmark_identity_status?.replaceAll('_',' ')}</p>}
        {[...(r.action_version_ids??[]),...(r.benchmark_action_version_ids??[])].filter((v,i,ids)=>ids.indexOf(v)===i).map(id=>
          <p key={id}><a href={http.getUri({url:`/research/source-evidence/version/${id}`,params:{as_of:inv.definition.as_of}})} target="_blank" rel="noreferrer">Corporate action #{id}</a></p>)}
        <p>Security bar versions · {r.bar_version_ids.join(', ') || 'None'}</p>
        <p>Benchmark bar versions · {r.benchmark_version_ids.join(', ') || 'None'}</p></details>)}
      <div className="tool-controls"><button disabled={!page} onClick={()=>setPage(page-1)}>Previous outcomes</button><button disabled={(page+1)*25>=rows.length} onClick={()=>setPage(page+1)}>Next outcomes</button></div>
    </>}{error && <p role="alert">{journalError(error)}</p>}</section>
}

export function InvestigationPanel({ticker,asOf,initialId}:{ticker:string;asOf?:string|null;initialId?:number|null}) {
  const cache=useQueryClient(),[id,setId]=useState<number|null>(asOf ? null : initialId??null),[form,setForm]=useState(!!asOf),[offset,setOffset]=useState(0)
  const list=useQuery({queryKey:['investigations',offset],enabled:!asOf,queryFn:async ()=>
    (await http.get<Investigation[]>(base,{params:{offset,limit:25}})).data})
  const item=useQuery({queryKey:['investigations','item',id],enabled:!!id,
    queryFn:async ()=>(await http.get<Investigation>(`${base}/${id}`)).data})
  return <div className="research-tools"><div className="tool-controls">
    <button onClick={()=>{setForm(!form);setId(null)}}>{form?'Close form':'New investigation'}</button>
    {asOf ? <p>New comparisons use only evidence available by {asOf}.</p> : <><label>Investigation<select value={id??''} onChange={e=>{setId(Number(e.target.value)||null);setForm(false)}}>
      <option value="">Select an investigation</option>{list.data?.map(v=><option key={v.id} value={v.id}>{v.definition.question}</option>)}</select></label>
    {offset>0 && <button onClick={()=>setOffset(offset-25)}>Previous investigations</button>}
    {list.data?.length===25 && <button onClick={()=>setOffset(offset+25)}>Next investigations</button>}</>}</div>
    {form && <DefinitionForm ticker={ticker} asOf={asOf} created={inv=>{
      cache.setQueryData(['investigations','item',inv.id],inv);cache.invalidateQueries({queryKey:['investigations']});setOffset(0);setId(inv.id);setForm(false)
    }} />}
    {item.data && !form && <Comparison inv={item.data} key={item.data.id} />}
    {(list.error||item.error) && <p role="alert">{journalError(list.error||item.error)}</p>}</div>
}
