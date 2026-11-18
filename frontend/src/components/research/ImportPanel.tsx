import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { http } from '../../lib/api'
import { journalError } from '../../lib/journalApi'

const fields = ['id','date','timestamp','ticker','description','value','price','size','venue','condition','published_at','operation']
type Preview = {headers:string[]; mapping:Record<string,string>; rows:number; counts:Record<string,number>;
  preview:{line:number|null; ticker:string; date:string; action:string; unit:string; prior_version:number|null; values:Record<string,unknown>|null}[];
  errors:{line:number;message:string}[]; error_count:number; preview_token:string}
type Upload = {filename:string; content_base64:string; ticker:string; dataset:string; source:string; source_url:string|null;
  classification:string; unit:string; venue:string; condition:string; mapping:Record<string,string>;
  coverage:{start:string;end:string;venue:string;condition:string}|null}

function readFile(file:File):Promise<string> {
  return new Promise((resolve,reject)=>{
    const reader = new FileReader()
    reader.onload = ()=>resolve(String(reader.result).split(',')[1])
    reader.onerror = ()=>reject(new Error('Could not read the selected file'))
    reader.readAsDataURL(file)
  })
}

export function ImportPanel({ticker}:{ticker:string}) {
  const cache = useQueryClient()
  const [result,setResult] = useState<Preview|null>(null)
  const [payload,setPayload] = useState<Upload|null>(null)
  const [mapping,setMapping] = useState<Record<string,string>>({})
  const [headers,setHeaders] = useState<string[]>([])
  const [complete,setComplete] = useState(false)
  const [revision,setRevision] = useState(0)
  const [saved,setSaved] = useState(false)
  function invalidate() {setResult(null);setPayload(null);setSaved(false);setRevision(v=>v+1)}
  const preview = useMutation({mutationFn:async (form:FormData)=>{
    const value = (key:string)=>String(form.get(key) ?? '').trim()
    const file = form.get('file')
    if (!(file instanceof File) || !file.size || file.size>8*1024*1024) throw Error('Choose a file up to 8 MiB.')
    const extra:unknown = JSON.parse(value('extra') || '{}')
    if (!extra || Array.isArray(extra) || typeof extra!=='object' || !Object.values(extra).every(v=>typeof v==='string')) {
      throw Error('Additional mappings require a JSON object of field names and column headers.')
    }
    const input:Upload = {filename:file.name,content_base64:await readFile(file),ticker,dataset:value('dataset'),
      source:value('source'),source_url:value('url') || null,classification:value('classification'),unit:value('unit'),
      venue:value('venue'),condition:value('condition'),mapping:{...mapping,...extra},
      coverage:complete?{start:value('start'),end:value('end'),venue:value('venue'),condition:value('condition')}:null}
    const data = (await http.post<Preview>('/research/imports/preview',input)).data
    return {input,data}
  },onSuccess:({input,data})=>{setResult(data);setPayload(input);setHeaders(data.headers);setMapping(data.mapping)}})
  const confirm = useMutation({mutationFn:async ()=>{
    if (!payload || !result) throw Error('Preview the current mapping before confirming.')
    return (await http.post<Preview>('/research/imports/confirm',{...payload,preview_token:result.preview_token})).data
  },onSuccess:()=>{setSaved(true);cache.invalidateQueries({queryKey:['source-evidence']});setPayload(null)}})
  function submit(e:FormEvent<HTMLFormElement>) {
    e.preventDefault()
    setSaved(false)
    preview.mutate(new FormData(e.currentTarget))
  }
  const error = preview.error ?? confirm.error
  return <div className="research-tools"><form className="tool-form" onSubmit={submit} onChange={invalidate}>
    <fieldset disabled={preview.isPending || confirm.isPending}>
      <label>Evidence file<input name="file" type="file" required accept=".csv,.tsv,.xlsx" onChange={()=>{setHeaders([]);setMapping({})}} /></label>
      <label>Dataset<select name="dataset">{['print','swap','tariff','news','social','spreadsheet'].map(v=><option key={v}>{v}</option>)}</select></label>
      <label>Source name<input name="source" required /></label><label>Source URL<input type="url" name="url" required={complete} /></label>
      <label>Evidence class<select name="classification"><option value="observation">Source observation</option>
        <option value="attributed_claim">Attributed claim</option><option value="hypothesis">Hypothesis</option></select></label>
      <label>Unit<input name="unit" required placeholder="shares, USD, or text" /></label>
      <label>Venue<input name="venue" required={complete} /></label><label>Condition<input name="condition" required={complete} /></label>
      <label className="full-width"><input type="checkbox" checked={complete} onChange={e=>setComplete(e.target.checked)} />
        This file contains every matching observation for this ticker, venue, condition and date range.</label>
      {complete && <><label>Coverage start<input type="date" name="start" required /></label><label>Coverage end<input type="date" name="end" required /></label>
        <p className="full-width">Confirming withdraws previously imported observations omitted from this population.</p></>}
      {headers.length>0 && <details open className="full-width"><summary>Column mapping</summary>
        <div className="field-grid">{fields.map(field=><label key={field}>{field}<select value={mapping[field] ?? ''}
          onChange={e=>setMapping(v=>({...v,[field]:e.target.value}))}><option value="">Unmapped</option>
          {headers.map(h=><option key={h}>{h}</option>)}</select></label>)}</div></details>}
      <details className="full-width"><summary>Additional column mappings</summary><label>JSON field mapping
        <textarea name="extra" placeholder={'{"counterparty_type":"Reported type"}'} /></label></details>
      <button>Preview import</button>
    </fieldset></form>
    {result && <div key={revision}><h3>Preview</h3><p>{result.rows} source rows · {Object.entries(result.counts).map(([k,v])=>`${k} ${v}`).join(' · ')}</p>
      {result.errors.map((e,i)=><p role="alert" key={i}>Row {e.line} · {e.message}</p>)}
      <p>{result.error_count ? `${result.error_count} mapping errors` : 'Review the identity, values and revisions before confirming.'}</p>
      {result.preview.map((r,i)=><details key={i}><summary>{r.ticker} · {r.date} · {r.action} · {r.unit}</summary>
        <p>Prior version · {r.prior_version ?? 'None'}</p><pre>{JSON.stringify(r.values,null,2)}</pre></details>)}
      {!saved && <button disabled={!payload || result.error_count>0 || confirm.isPending} onClick={()=>confirm.mutate()}>Confirm import</button>}</div>}
    {saved && <p role="status">Import confirmed. The original file and source versions are available in Evidence.</p>}
    {error && <p role="alert">{journalError(error)}</p>}
  </div>
}
