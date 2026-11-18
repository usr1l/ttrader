import { useState } from 'react'
import { useOptionsActivity, useOptionExpirations } from '../../hooks/useResearch'
import { researchTime } from '../../lib/research'
import { HistoryBars, Metric, ResearchError } from './ResearchShared'
import { actionClass, selectClass, value } from './formatting'

export function OptionsActivityPanel({ ticker }: { ticker: string }) {
  const [selection, setSelection] = useState('')
  const [side, setSide] = useState<'call' | 'put'>('call')
  const expirations = useOptionExpirations(ticker)
  const expiration = selection || expirations.data?.[0]
  const query = useOptionsActivity(ticker, expiration)
  const data = query.data
  const contracts = (side === 'call' ? data?.calls : data?.puts) ?? []
  const sorted = [...contracts].sort((a, b) => (b.volume ?? -1) - (a.volume ?? -1))
  return <div className="space-y-2 p-3">
    <div className="flex flex-wrap items-center gap-2 text-[11px]">
      <span className="mr-auto text-ink-mute">Options activity snapshot; live feed unavailable</span>
      <select className={selectClass} aria-label="Options expiration" value={expiration ?? ''} onChange={e => setSelection(e.target.value)} disabled={!expirations.data?.length}>
        {!expirations.data?.length && <option value="">No expirations</option>}
        {expirations.data?.map(d => <option key={d}>{d}</option>)}
      </select>
      <button className={actionClass} disabled={query.isFetching || expirations.isFetching} onClick={() => { void expirations.refetch(); if (expiration) void query.refetch() }}>Refresh</button>
    </div>
    <ResearchError error={query.error ?? expirations.error} />
    {(query.isLoading || expirations.isLoading) && <p className="text-[11px] text-ink-faint">Fetching option contracts...</p>}
    {data && <>
      <p className="text-[10px] text-ink-faint">Retrieved {researchTime(data.retrieved_at)} from {data.source}. Source delay: {data.delay}. OI reference date: {data.open_interest_date ?? 'unavailable'}. Totals cover {data.contracts_with_volume}/{data.contract_count} contracts in this expiration.</p>
      <div className="grid grid-cols-3 gap-3">
        <Metric label="Call volume (contracts)">{value(data.call_volume)}</Metric>
        <Metric label="Put volume (contracts)">{value(data.put_volume)}</Metric>
        <Metric label="Put/call volume ratio">{value(data.put_call_ratio, 2)}</Metric>
      </div>
      <div className="flex gap-1">{(['call', 'put'] as const).map(s => <button className={`${actionClass} ${side === s ? 'border-brand/50 text-brand' : ''}`} key={s} onClick={() => setSide(s)}>{s === 'call' ? 'Calls' : 'Puts'}</button>)}</div>
      <HistoryBars label={`${side} volume by strike, selected expiration`} points={[...contracts].sort((a, b) => a.strike - b.strike).filter(c => c.volume !== null).map(c => ({ date: `$${c.strike}`, value: c.volume as number }))} />
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap text-right font-mono text-[10px]">
          <caption className="sr-only">{ticker} {expiration} {side} contracts, sorted by volume</caption>
          <thead className="text-ink-faint"><tr>{['Strike', 'Bid', 'Ask', 'Volume', 'OI', 'Vol/OI', 'IV', 'Last trade'].map(label => <th className="px-2 py-1 font-normal" key={label}>{label}</th>)}</tr></thead>
          <tbody>{sorted.map(c => <tr className="border-t border-line/50" key={c.contract_symbol} title={c.contract_symbol}>
            <td className="px-2 py-1">{value(c.strike, 2)}</td><td>{value(c.bid, 2)}</td><td>{value(c.ask, 2)}</td>
            <td>{value(c.volume)}</td><td>{value(c.open_interest)}</td>
            <td>{value(c.volume !== null && c.open_interest !== null && c.open_interest > 0 ? c.volume / c.open_interest : null, 2)}</td>
            <td>{c.implied_volatility !== null ? `${value(c.implied_volatility * 100, 1)}%` : 'Unavailable'}</td>
            <td className="pl-2">{researchTime(c.last_trade_at)}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <details className="text-[10px] text-ink-faint"><summary>Interpretation and feed limits</summary>{data.notes.map(note => <p className="mt-1" key={note}>{note}</p>)}</details>
    </>}
    {!expirations.isLoading && !expirations.error && !expirations.data?.length && <p className="text-[11px] text-ink-faint">No option expirations are available from the provider.</p>}
  </div>
}
