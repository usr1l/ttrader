import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { http } from '../../lib/api'
import { journalError } from '../../lib/journalApi'

type Evidence = {id:number; dataset:string; scope:string; key:string; day:string; values: Record<string,unknown> | null;
  unit:string; status:string; revision:number; sha256:string; source_url:string; available_at:string;
  first_seen_at:string; retrieved_at:string; published_at:string|null; publication_day:string|null}

export function EvidencePanel({ticker, start, end, asOf}: {ticker:string; start?:string|null; end?:string|null; asOf?:string|null}) {
  const [history,setHistory] = useState(false)
  const [dataset,setDataset] = useState('')
  const [offset,setOffset] = useState(0)
  const result = useQuery({queryKey:['source-evidence',ticker,start,end,asOf,history,dataset,offset],
    queryFn:async ()=>(await http.get<Evidence[]>(`/research/${encodeURIComponent(ticker)}/source-evidence`,
      {params:{start,end,as_of:asOf,history,dataset:dataset || undefined,offset,limit:25}})).data})
  return <div className="research-tools"><div className="tool-controls">
    <label>Dataset filter<input value={dataset} onChange={e=>{setDataset(e.target.value);setOffset(0)}} placeholder="All sources" /></label>
    <label><input type="checkbox" checked={history} onChange={e=>{setHistory(e.target.checked);setOffset(0)}} /> Show earlier revisions</label></div>
    {result.error && <p role="alert">{journalError(result.error)}</p>}
    {result.data?.length===0 && <p>No source evidence in this selection.</p>}
    {result.data?.map(row=><details key={row.id}><summary>{row.day} · {row.dataset} · {row.scope} · {row.status} v{row.revision} · #{row.id}</summary>
      {row.values && <dl className="evidence-fields">{Object.entries(row.values).map(([k,v])=><div key={k}><dt>{k}</dt><dd>{v == null ? 'Unknown' : typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd></div>)}</dl>}
      <p>Unit · {row.unit} · Published · {row.published_at || row.publication_day || 'Unverified'}</p>
      <p>Available by {row.available_at} · First seen {row.first_seen_at} · Retrieved {row.retrieved_at}</p>
      <p>{/^https?:\/\//.test(row.source_url) ? <a href={row.source_url} rel="noreferrer" target="_blank">Source</a> : row.source_url}
      {' · '}{asOf && Date.parse(row.retrieved_at) > Date.parse(asOf) ? 'Original file retrieved after cutoff'
        : <a href={http.getUri({url:`/research/source-evidence/version/${row.id}/artifact`,params:{as_of:asOf}})} download>Download original</a>}</p>
      <code>SHA-256 {row.sha256}</code>
    </details>)}
    <div className="tool-controls"><button disabled={!offset} onClick={()=>setOffset(offset-25)}>Previous evidence</button>
      <button disabled={result.data?.length!==25} onClick={()=>setOffset(offset+25)}>Next evidence</button></div>
  </div>
}
