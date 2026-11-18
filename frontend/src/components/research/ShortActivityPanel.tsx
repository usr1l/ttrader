import { usePublicRefresh, useShortActivity } from '../../hooks/useResearch'
import { HistoryBars, Metric, ResearchError, Sources } from './ResearchShared'
import { actionClass, value } from './formatting'

export function ShortActivityPanel({ ticker, publicBy }: { ticker: string; publicBy?: string | null }) {
  const query = useShortActivity(ticker, publicBy)
  const refresh = usePublicRefresh(ticker, ['short_interest', 'short_volume'])
  const data = query.data
  const latest = data?.short_interest.at(-1)
  const volume = data?.short_volume.at(-1)
  const change = latest?.previous_shares_short !== null && latest?.previous_shares_short !== undefined
    ? latest.shares_short - latest.previous_shares_short : null
  const failures = refresh.data?.results.filter(r => r.status === 'error') ?? []
  return <div className="space-y-2 p-3">
    <div className="flex items-center justify-between gap-2 text-[11px]">
      <span className="text-ink-mute">Reported short positions and off-exchange activity</span>
      {!publicBy && <button className={actionClass} disabled={refresh.isPending} onClick={() => refresh.mutate()}>{refresh.isPending ? 'Refreshing...' : 'Refresh FINRA'}</button>}
    </div>
    <ResearchError error={query.error ?? (!publicBy && refresh.error)} />
    {query.isLoading && <p className="text-[11px] text-ink-faint">Loading stored observations...</p>}
    {data && !latest && <p className="text-[11px] text-ink-faint">
      {publicBy ? `No short-interest report for ${ticker} was available by this cutoff.`
        : `No short-interest history stored for ${ticker}. Refresh FINRA to import available reports.`}
    </p>}
    {!publicBy && failures.length > 0 && <p role="alert" className="text-[11px] text-bear">{failures.length} source request(s) unavailable. Existing data remains visible; details below.</p>}
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Metric label={`Shares short (${latest?.settlement_date ?? 'no report'})`}>{value(latest?.shares_short)}</Metric>
      <Metric label="Change from previous report">{value(change)}</Metric>
      <Metric label="Reported days to cover">{value(latest?.days_to_cover, 2)}</Metric>
      <Metric label={`FINRA short-volume share (${volume?.trade_date ?? 'no file'})`}>{volume?.short_ratio != null ? `${value(volume.short_ratio * 100, 1)}%` : 'Unavailable'}</Metric>
    </div>
    <HistoryBars label="Reported shares short by settlement date" points={(data?.short_interest ?? []).map(p => ({ date: p.settlement_date, value: p.shares_short }))} />
    <HistoryBars percent label="Short volume / total volume within the same FINRA file" points={(data?.short_volume ?? []).filter(p => p.short_ratio !== null).map(p => ({ date: p.trade_date, value: (p.short_ratio as number) * 100 }))} />
    {volume && <p className="text-[10px] text-ink-faint">{value(volume.short_volume)} short shares / {value(volume.total_volume)} FINRA-reported shares. Facilities: {volume.markets}. Daily short-sale volume does not measure positions remaining open.</p>}
    {latest?.revision && <p className="text-[10px] text-ink-mute">FINRA marked the latest observation as revised.</p>}
    <p className="text-[10px] text-ink-faint">Borrow availability, borrow fees and complete fund-level short positions are unavailable in this free-data view.</p>
    {data && <Sources sources={data.sources} notes={data.notes} />}
  </div>
}
