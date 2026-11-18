import axios from 'axios'
import { useMemo, useState } from 'react'
import { api, type UnusualOption } from '../lib/api'
import { activityReason } from '../lib/research'
import {
  IconActivity,
  IconCandle,
  IconLayers,
  IconTrendDown,
  IconTrendUp,
} from './icons'

type Props = {
  ticker: string
}

type ButtonState = 'idle' | 'running' | 'done' | 'error'

type ActionKey =
  | 'snapshot'
  | 'compact'
  | 'backfill'
  | 'scrape'
  | 'pipeline'
  | 'rollup'

type LastResult = {
  summary: string
  tone: 'ok' | 'error'
  ts: number
}

function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

function detailFromResponse(data: unknown): string {
  if (typeof data === 'string') return data
  if (data && typeof data === 'object') {
    if ('detail' in data) {
      const detail = (data as { detail: unknown }).detail
      return typeof detail === 'string' ? detail : prettyJson(detail)
    }
    if ('error' in data) {
      const error = (data as { error: unknown }).error
      return typeof error === 'string' ? error : prettyJson(error)
    }
    return prettyJson(data)
  }
  return ''
}

function formatError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const status = err.response?.status
    const detail = detailFromResponse(err.response?.data)
    if (status) return detail ? `HTTP ${status}: ${detail}` : `HTTP ${status}: ${err.message}`
    return err.message
  }
  if (err && typeof err === 'object' && 'message' in err) {
    return String((err as { message: unknown }).message)
  }
  return String(err)
}

export function DevPanel({ ticker }: Props) {
  const [states, setStates] = useState<Record<ActionKey, ButtonState>>({
    snapshot: 'idle',
    compact: 'idle',
    backfill: 'idle',
    scrape: 'idle',
    pipeline: 'idle',
    rollup: 'idle',
  })
  const [results, setResults] = useState<Record<ActionKey, LastResult | null>>({
    snapshot: null,
    compact: null,
    backfill: null,
    scrape: null,
    pipeline: null,
    rollup: null,
  })
  const [years, setYears] = useState(1)
  const [backfillOptions, setBackfillOptions] = useState(false)
  const [lastOutput, setLastOutput] = useState<string>('')
  const [unusual, setUnusual] = useState<UnusualOption[] | null>(null)
  const [unusualLoading, setUnusualLoading] = useState(false)
  const [unusualError, setUnusualError] = useState<string | null>(null)

  async function run<T>(key: ActionKey, fn: () => Promise<T>, summarize: (r: T) => string) {
    setStates((s) => ({ ...s, [key]: 'running' }))
    try {
      const out = await fn()
      setLastOutput(prettyJson(out))
      setResults((r) => ({
        ...r,
        [key]: { summary: summarize(out), tone: 'ok', ts: Date.now() },
      }))
      setStates((s) => ({ ...s, [key]: 'done' }))
      // revert to idle after 2s so buttons are usable again
      setTimeout(() => setStates((s) => ({ ...s, [key]: 'idle' })), 2000)
    } catch (err: unknown) {
      const msg = formatError(err)
      setLastOutput(msg)
      setResults((r) => ({
        ...r,
        [key]: { summary: msg.slice(0, 80), tone: 'error', ts: Date.now() },
      }))
      setStates((s) => ({ ...s, [key]: 'error' }))
      setTimeout(() => setStates((s) => ({ ...s, [key]: 'idle' })), 3000)
    }
  }

  async function fetchUnusual() {
    if (!ticker) return
    setUnusualLoading(true)
    try {
      const data = await api.unusualForTicker(ticker, 7, 20)
      setUnusual(data)
      setUnusualError(null)
    } catch (err: unknown) {
      setUnusualError(formatError(err))
      setUnusual([])
    } finally {
      setUnusualLoading(false)
    }
  }

  const actions = useMemo(
    () => [
      {
        key: 'snapshot' as ActionKey,
        label: 'Snapshot now',
        hint: 'Options chains → history + unusual',
        icon: <IconCandle className="h-4 w-4" />,
        accent: 'text-brand',
        run: () =>
          run('snapshot', api.runSnapshot, (r) =>
            `${r.contracts_written} contracts, ${r.flagged_inserted} flagged`,
          ),
      },
      {
        key: 'compact' as ActionKey,
        label: 'Compact now',
        hint: 'SQLite → Parquet roll-out',
        icon: <IconLayers className="h-4 w-4" />,
        run: () =>
          run('compact', api.runCompact, (r) => {
            const total = r.results.reduce((sum, x) => sum + x.rows_moved, 0)
            return `${total} rows moved`
          }),
      },
      {
        key: 'backfill' as ActionKey,
        label: `Backfill ${ticker}`,
        hint: `${years}y equity${backfillOptions ? ' + options' : ''}`,
        icon: <IconActivity className="h-4 w-4" />,
        accent: 'text-bull',
        run: () =>
          run(
            'backfill',
            () => api.runBackfill([ticker], years, backfillOptions),
            (r) =>
              `${r.equity_rows_total} rows equity${
                backfillOptions ? `, ${r.options_rows_total} options` : ''
              }`,
          ),
      },
      {
        key: 'scrape' as ActionKey,
        label: 'Scrape Reddit',
        hint: 'Fetch new mentions',
        icon: <IconTrendUp className="h-4 w-4" />,
        run: () =>
          run('scrape', api.runSentimentScrape, (r) => {
            const rr = r as { inserted?: number; fetched?: number }
            return `${rr.inserted ?? 0} inserted / ${rr.fetched ?? 0} fetched`
          }),
      },
      {
        key: 'pipeline' as ActionKey,
        label: 'Score mentions',
        hint: 'BERT + LLM escalation',
        icon: <IconTrendDown className="h-4 w-4" />,
        run: () =>
          run('pipeline', api.runSentimentPipeline, (r) => {
            const rr = r as { scored?: number; escalated?: number }
            return `${rr.scored ?? 0} scored, ${rr.escalated ?? 0} escalated`
          }),
      },
      {
        key: 'rollup' as ActionKey,
        label: 'Rebuild rollups',
        hint: '5m / 1h / 24h / 7d',
        icon: <IconActivity className="h-4 w-4" />,
        run: () =>
          run('rollup', api.runSentimentRollup, (r) => {
            const rr = r as { tickers_rolled?: number; inserted?: number }
            return `${rr.tickers_rolled ?? 0} tickers, ${rr.inserted ?? 0} new rows`
          }),
      },
    ],
    [ticker, years, backfillOptions],
  )

  return (
    <>

      {/* Backfill controls */}
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-2.5 py-1.5">
        <label className="flex items-center gap-1.5 text-[11px] text-ink-mute">
          Years
          <select
            value={years}
            onChange={(e) => setYears(Number(e.target.value))}
            className="rounded border border-line bg-bg-elevated px-1.5 py-0.5 text-[11px] text-ink focus:border-brand/50 focus:outline-none"
          >
            {[1, 2, 5, 10].map((y) => (
              <option key={y} value={y}>
                {y}y
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-[11px] text-ink-mute">
          <input
            type="checkbox"
            checked={backfillOptions}
            onChange={(e) => setBackfillOptions(e.target.checked)}
            className="rounded border-line bg-bg-elevated accent-brand"
          />
          include options
        </label>
      </div>

      {/* Action buttons */}
      <div className="grid grid-cols-2 gap-px bg-line-muted">
        {actions.map((a) => {
          const state = states[a.key]
          const res = results[a.key]
          return (
            <button
              key={a.key}
              onClick={a.run}
              disabled={state === 'running'}
              className={`group flex flex-col items-start gap-1 bg-bg-raised/60 px-2.5 py-2 text-left transition-colors disabled:opacity-60 ${
                state === 'done'
                  ? 'bg-bull-soft/40'
                  : state === 'error'
                    ? 'bg-bear-soft/40'
                    : 'hover:bg-bg-hover/70'
              }`}
            >
              <span
                className={`flex h-7 w-7 items-center justify-center rounded-md border border-line bg-bg-elevated ${
                  a.accent ?? 'text-ink-mute'
                }`}
              >
                {state === 'running' ? (
                  <span className="h-3 w-3 animate-spin rounded-full border border-current border-t-transparent" />
                ) : (
                  a.icon
                )}
              </span>
              <div className="min-w-0">
                <div className="text-[12px] font-medium text-ink-bright">
                  {a.label}
                </div>
                <div
                  className={`truncate text-[10.5px] ${
                    res && Date.now() - res.ts < 5000
                      ? res.tone === 'ok'
                        ? 'text-bull'
                        : 'text-bear'
                      : 'text-ink-faint'
                  }`}
                >
                  {res && Date.now() - res.ts < 5000 ? res.summary : a.hint}
                </div>
              </div>
            </button>
          )
        })}
      </div>

      {/* Unusual options quick-look */}
      <div className="border-t border-line px-2.5 py-1.5">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="text-[11px] font-medium uppercase tracking-wider text-ink-mute">
            Unusual {ticker} (7d)
          </span>
          <button
            onClick={fetchUnusual}
            className="rounded px-1.5 py-0.5 text-[10.5px] font-medium text-brand hover:bg-brand/10"
          >
            {unusualLoading ? 'loading…' : 'fetch'}
          </button>
        </div>
        {unusualError ? (
          <div className="text-[11px] text-bear">{unusualError}</div>
        ) : unusual === null ? (
          <div className="text-[11px] text-ink-faint">
            Click fetch to pull recent flagged contracts
          </div>
        ) : unusual.length === 0 ? (
          <div className="text-[11px] text-ink-faint">No unusual activity in window</div>
        ) : (
          <div className="max-h-[180px] space-y-1 overflow-y-auto">
            {unusual.slice(0, 8).map((u) => (
              <div
                key={u.contract_symbol + u.as_of}
                className="flex items-center justify-between gap-2 rounded border border-line/70 bg-bg-elevated/40 px-2 py-1 text-[11px]"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`rounded px-1 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider ${
                        u.side === 'call'
                          ? 'bg-bull-soft text-bull'
                          : 'bg-bear-soft text-bear'
                      }`}
                    >
                      {u.side}
                    </span>
                    <span className="tabular font-mono text-[11px] text-ink-bright">
                      ${u.strike.toFixed(0)} · {u.expiration}
                    </span>
                  </div>
                  <div className="truncate text-[10px] text-ink-faint">
                    {u.reasons.map(activityReason).join(' · ')}
                  </div>
                </div>
                <div className="text-right">
                  <div className="tabular font-mono text-[11px] text-ink">
                    {u.vol_oi_ratio != null ? `${u.vol_oi_ratio.toFixed(1)}×` : '—'}
                  </div>
                  <div className="tabular text-[9.5px] text-ink-faint">
                    vol {u.volume?.toLocaleString() ?? (u.volume_status === 'legacy_ambiguous_zero' ? 'unknown (legacy zero)' : 'unreported')}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Raw last-response panel for debugging */}
      {lastOutput && (
        <details className="border-t border-line px-2.5 py-1.5">
          <summary className="cursor-pointer text-[10.5px] uppercase tracking-wider text-ink-faint hover:text-ink">
            Last response
          </summary>
          <pre className="mt-1.5 max-h-40 overflow-auto rounded bg-bg-elevated p-2 font-mono text-[10px] text-ink-mute">
            {lastOutput}
          </pre>
        </details>
      )}
    </>
  )
}
