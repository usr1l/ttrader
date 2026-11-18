import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { http } from '../../lib/api'
import { journalError } from '../../lib/journalApi'

type RuleSet = {version:number; daily_move_pct:number; five_minute_move_pct:number; volume_multiple:number;
  rsi_low:number; rsi_high:number; macd_cross:boolean}
type Candidate = {id:number; ticker:string; event_date:string; origin:string; status:string; annotation:string;
  entry_id:number|null; triggers:{rule:string; rule_version:number; value:number; timestamp:string; interval:string;
    bar_version_id:number; input_version_ids:number[]; superseded_by_version_id:number|null; rule_parameters:RuleSet}[]}
const numericRules = {daily_move_pct:'Daily move (%)',five_minute_move_pct:'Five-minute move (%)',volume_multiple:'Prior volume multiple',
  rsi_low:'Lower RSI threshold',rsi_high:'Upper RSI threshold'} as const

function RuleEditor({rules}:{rules:RuleSet}) {
  const cache = useQueryClient()
  const save = useMutation({mutationFn:async (body:RuleSet)=>(await http.put<RuleSet>('/research/review/rules',body)).data,
    onSuccess:r=>cache.setQueryData(['review-rules'],r)})
  function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    const next = {...rules,macd_cross:data.has('macd_cross')}
    for (const key of Object.keys(numericRules) as (keyof typeof numericRules)[]) next[key]=Number(data.get(key))
    save.mutate(next)
  }
  return <details><summary>Detection rules · v{rules.version}</summary><form className="tool-form" onSubmit={submit}>
    <fieldset>{(Object.keys(numericRules) as (keyof typeof numericRules)[]).map(k=><label key={k}>{numericRules[k]}
      <input required type="number" name={k} defaultValue={rules[k]} step="any" min="0.001" /></label>)}
      <label><input type="checkbox" name="macd_cross" defaultChecked={rules.macd_cross} /> MACD signal crossings</label>
      <button disabled={save.isPending}>Save rule version</button>
    </fieldset>{save.error && <p role="alert">{journalError(save.error)}</p>}
  </form></details>
}

function Episode({row,onEntry}:{row:Candidate; onEntry:(id:number)=>void}) {
  const [note,setNote]=useState(row.annotation)
  const cache=useQueryClient()
  const update=useMutation({mutationFn:async (status?:string)=>
    (await http.patch(`/research/review/candidates/${row.id}`,{annotation:note,status})).data,
    onSuccess:()=>Promise.all([cache.invalidateQueries({queryKey:['inbox']}),cache.invalidateQueries({queryKey:['journal']}),
      cache.invalidateQueries({queryKey:['digest']})])})
  return <details><summary>{row.event_date} · {row.ticker} · {row.triggers.length} triggers · {row.status}</summary>
    {row.triggers.map(t=><details key={t.rule+t.bar_version_id+t.rule_version}>
      <summary>{t.timestamp} · {t.interval} · {t.rule} · {t.value.toFixed(2)} · rule v{t.rule_version}</summary>
      <p>Bar #{t.bar_version_id} · inputs {t.input_version_ids.map((id,i)=><span key={id}>{i ? ', ' : ''}
        <a href={http.getUri({url:`/research/review/bars/${id}`})} target="_blank" rel="noreferrer">#{id}</a></span>)}</p>
      {t.superseded_by_version_id && <p>Later correction · bar #{t.superseded_by_version_id}</p>}
      <pre>{JSON.stringify(t.rule_parameters,null,2)}</pre>
    </details>)}
    <label>Review annotation<textarea value={note} onChange={e=>setNote(e.target.value)} /></label>
    <div className="tool-controls"><button disabled={update.isPending} onClick={()=>update.mutate(undefined)}>Save annotation</button>
      {row.status!=='accepted' && <button disabled={update.isPending} onClick={()=>update.mutate('accepted')}>Accept into journal</button>}
      {row.status==='pending' && <button disabled={update.isPending} onClick={()=>update.mutate('dismissed')}>Dismiss</button>}
      {row.entry_id && <button onClick={()=>onEntry(row.entry_id!)}>Open journal entry</button>}</div>
    {update.error && <p role="alert">{journalError(update.error)}</p>}
  </details>
}

export function ReviewPanel({ticker,onEntry}:{ticker:string;onEntry:(id:number)=>void}) {
  const [origin,setOrigin]=useState('current'), [status,setStatus]=useState('pending'), [offset,setOffset]=useState(0)
  const cache=useQueryClient()
  const rules=useQuery({queryKey:['review-rules'],queryFn:async ()=>(await http.get<RuleSet>('/research/review/rules')).data})
  const list=useQuery({queryKey:['inbox',ticker,origin,status,offset],queryFn:async ()=>
    (await http.get<Candidate[]>('/research/review/candidates',{params:{ticker,origin,status,offset,limit:25}})).data,refetchInterval:30000})
  const scan=useMutation({mutationFn:()=>http.post('/research/review/rescan',null,{params:{ticker},timeout:120000}),
    onSuccess:()=>{setOrigin('historical');setOffset(0);cache.invalidateQueries({queryKey:['inbox',ticker]})}})
  const error=rules.error ?? list.error ?? scan.error
  return <div className="research-tools">{rules.data && <RuleEditor key={rules.data.version} rules={rules.data} />}
    <div className="tool-controls"><label>Capture<select value={origin} onChange={e=>{setOrigin(e.target.value);setOffset(0)}}>
      <option value="current">Newly observed</option><option value="historical">Historical backfill</option></select></label>
      <label>Review status<select value={status} onChange={e=>{setStatus(e.target.value);setOffset(0)}}>
        {['pending','accepted','dismissed'].map(s=><option key={s}>{s}</option>)}</select></label>
      <button disabled={scan.isPending} onClick={()=>scan.mutate()}>Rescan captured history</button></div>
    {list.data?.map(c=><Episode key={c.id} row={c} onEntry={onEntry} />)}
    {list.data?.length===0 && <p>No episodes match these filters.</p>}
    <div className="tool-controls"><button disabled={!offset} onClick={()=>setOffset(offset-25)}>Previous episodes</button>
      <button disabled={list.data?.length!==25} onClick={()=>setOffset(offset+25)}>Next episodes</button></div>
    {error && <p role="alert">{journalError(error)}</p>}
  </div>
}

type Digest = {start:string;end:string;new_candidates:number;historical_candidates:number;accepted:number;dismissed:number;
  journal_entries:number;investigations:number;journal_entry_ids:number[];investigation_ids:number[]}
export function DigestPanel({ticker,onEntry,onInvestigation}:{ticker:string;onEntry:(id:number)=>void;onInvestigation:(id:number)=>void}) {
  const [end,setEnd]=useState('')
  const [all,setAll]=useState(false)
  const result=useQuery({queryKey:['digest',all?null:ticker,end],queryFn:async ()=>
    (await http.get<Digest>('/research/review/digest',{params:{end:end||undefined,ticker:all?undefined:ticker}})).data})
  const d=result.data
  return <div className="research-tools"><div className="tool-controls"><label>Week ending<input type="date" value={end} onChange={e=>setEnd(e.target.value)} /></label>
    <label><input type="checkbox" checked={all} onChange={e=>setAll(e.target.checked)} /> All securities</label></div>
    {d && <><h3>{d.start} to {d.end}</h3><p>{d.new_candidates} new episodes · {d.accepted} accepted · {d.dismissed} dismissed · {d.historical_candidates} historical episodes</p>
      <p>{d.journal_entries} journal entries · {d.investigations} investigations</p>
      <div className="tool-controls">{d.journal_entry_ids.map(id=><button key={'entry'+id} onClick={()=>onEntry(id)}>Entry #{id}</button>)}
        {d.investigation_ids.map(id=><button key={'investigation'+id} onClick={()=>onInvestigation(id)}>Investigation #{id}</button>)}</div></>}
    {result.error && <p role="alert">{journalError(result.error)}</p>}</div>
}
