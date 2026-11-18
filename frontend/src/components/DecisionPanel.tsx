import { useMemo, useState } from 'react'
import type { ForecastFactor, ForecastLine, ForecastTradeSetup, StockForecast, TrainingRun } from '../types'
import { formatNumber } from '../lib/format'
import { useStrategies, useUpdateStrategy } from '../hooks/useForecast'
import { IconActivity, IconCheck, IconClock, IconSettings, IconTrendDown, IconTrendUp } from './icons'

type Props = {
  ticker: string
  forecast: StockForecast | undefined
  isLoading: boolean
  trainingRun: TrainingRun | null
  isTraining: boolean
  onStartTraining: (options: {
    years: number
    includeOptions: boolean
    publish: boolean
  }) => Promise<unknown>
}

export function DecisionPanel({
  ticker,
  forecast,
  isLoading,
  trainingRun,
  isTraining,
  onStartTraining,
}: Props) {
  const [years, setYears] = useState(2)
  const [includeOptions, setIncludeOptions] = useState(true)
  const [publish, setPublish] = useState(true)
  const [localError, setLocalError] = useState<string | null>(null)
  const { data: strategies, isLoading: strategiesLoading } = useStrategies()
  const updateStrategy = useUpdateStrategy()
  const lines = forecast?.lines ?? []
  const factors = forecast?.factors ?? []
  const setup = forecast?.trade_setup ?? null
  const metrics = forecast?.model_status.metrics ?? {}
  const expectancy = numberMetric(metrics, 'expectancy')
  const profitFactor = numberMetric(metrics, 'profit_factor')
  const trades = numberMetric(metrics, 'trades')
  const runActive = trainingRun?.status === 'queued' || trainingRun?.status === 'running'

  async function startTraining() {
    setLocalError(null)
    try {
      await onStartTraining({ years, includeOptions, publish })
    } catch (err) {
      setLocalError(formatPanelError(err))
    }
  }

  const missingData = useMemo(() => {
    const modelMissing = forecast?.model_status.missing_data ?? []
    const runMissing = trainingRun?.missing_data ?? []
    return Array.from(new Set([...modelMissing, ...runMissing])).slice(0, 4)
  }, [forecast, trainingRun])

  return (
    <>

      <div className="border-b border-line px-2.5 py-2">
        <div className="mb-2 grid grid-cols-[1fr_auto] items-center gap-2">
          <div className="min-w-0">
            <div className="truncate text-[12px] font-medium text-ink-bright">
              {ticker} forecast
            </div>
            <div className="truncate text-[10.5px] text-ink-faint">
              {trainingRun ? `run ${trainingRun.id} ${trainingRun.status}` : forecast?.model_status.message ?? 'No model'}
            </div>
          </div>
          <button
            onClick={startTraining}
            disabled={isTraining || runActive}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-brand/40 bg-brand/10 px-2.5 text-[11.5px] font-semibold text-brand transition-colors hover:bg-brand/15 disabled:opacity-50"
          >
            {isTraining || runActive ? (
              <span className="h-3 w-3 animate-spin rounded-full border border-current border-t-transparent" />
            ) : (
              <IconActivity className="h-3.5 w-3.5" />
            )}
            Train
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-[11px] text-ink-mute">
            Years
            <select
              value={years}
              onChange={(event) => setYears(Number(event.target.value))}
              className="rounded border border-line bg-bg-elevated px-1.5 py-0.5 text-[11px] text-ink focus:border-brand/50 focus:outline-none"
            >
              {[1, 2, 5, 10].map((year) => (
                <option key={year} value={year}>
                  {year}y
                </option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-1.5 text-[11px] text-ink-mute">
            <input
              type="checkbox"
              checked={includeOptions}
              onChange={(event) => setIncludeOptions(event.target.checked)}
              className="rounded border-line bg-bg-elevated accent-brand"
            />
            options chain
          </label>
          <label className="flex items-center gap-1.5 text-[11px] text-ink-mute">
            <input
              type="checkbox"
              checked={publish}
              onChange={(event) => setPublish(event.target.checked)}
              className="rounded border-line bg-bg-elevated accent-brand"
            />
            signal
          </label>
        </div>
        {localError && <div className="mt-2 text-[11px] text-bear">{localError}</div>}
      </div>

      {isLoading && !forecast ? (
        <div className="space-y-2 p-3">
          <div className="skeleton h-12 rounded-md" />
          <div className="skeleton h-20 rounded-md" />
        </div>
      ) : (
        <>
          <SetupBlock setup={setup} />
          <MetricsBlock expectancy={expectancy} profitFactor={profitFactor} trades={trades} />
          <LinesBlock lines={lines} />
          <FactorsBlock factors={factors} />
          <MissingDataBlock items={missingData} />
          <StrategyBlock
            strategies={strategies ?? []}
            isLoading={strategiesLoading}
            onToggle={(name, enabled) => updateStrategy.mutate({ name, payload: { enabled } })}
            onWeight={(name, weight) => updateStrategy.mutate({ name, payload: { weight } })}
          />
        </>
      )}
    </>
  )
}

function SetupBlock({ setup }: { setup: ForecastTradeSetup | null }) {
  if (!setup) {
    return (
      <div className="border-b border-line px-2.5 py-2.5 text-[11px] text-ink-faint">
        No trade setup passes the current threshold.
      </div>
    )
  }
  const Icon = setup.direction === 'LONG' ? IconTrendUp : IconTrendDown
  const tone = setup.direction === 'LONG' ? 'text-bull' : 'text-bear'
  return (
    <div className="border-b border-line px-2.5 py-2">
      <div className="mb-2 flex items-center justify-between">
        <div className={`flex items-center gap-1.5 text-[12px] font-semibold ${tone}`}>
          <Icon className="h-3.5 w-3.5" />
          {setup.direction}
        </div>
        <div className="font-mono text-[11px] tabular text-ink-mute">
          {(setup.confidence * 100).toFixed(0)}%
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2 font-mono text-[11px] tabular">
        <PriceCell label="Entry" value={setup.entry_price} />
        <PriceCell label="Target" value={setup.target_price} tone={setup.direction === 'LONG' ? 'text-bull' : 'text-bear'} />
        <PriceCell label="Stop" value={setup.stop_loss} tone="text-bear" />
        <PriceCell label="R/R" value={setup.reward_risk} suffix="x" />
      </div>
    </div>
  )
}

function MetricsBlock({
  expectancy,
  profitFactor,
  trades,
}: {
  expectancy: number | null
  profitFactor: number | null
  trades: number | null
}) {
  return (
    <div className="grid grid-cols-3 gap-px border-b border-line bg-line-muted">
      <Metric label="Expect" value={expectancy !== null ? `${(expectancy * 100).toFixed(2)}%` : '—'} />
      <Metric label="PF" value={profitFactor !== null ? formatNumber(profitFactor, 2) : '—'} />
      <Metric label="Trades" value={trades !== null ? formatNumber(trades, 0) : '—'} />
    </div>
  )
}

function LinesBlock({ lines }: { lines: ForecastLine[] }) {
  if (lines.length === 0) return null
  return (
    <div className="border-b border-line px-2.5 py-1.5">
      <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-ink-faint">
        Chart lines
      </div>
      <div className="grid grid-cols-2 gap-1">
        {lines.slice(0, 8).map((line) => (
          <div key={line.key} className="flex items-center justify-between gap-2 text-[11px]">
            <span className="min-w-0 truncate text-ink-mute">{line.label}</span>
            <span className="font-mono tabular text-ink" style={{ color: line.color }}>
              {formatNumber(line.price)}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function FactorsBlock({ factors }: { factors: ForecastFactor[] }) {
  if (factors.length === 0) return null
  return (
    <div className="border-b border-line px-2.5 py-1.5">
      <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-ink-faint">
        Factors
      </div>
      <div className="space-y-1.5">
        {factors.map((factor) => (
          <div key={factor.name}>
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="truncate text-[11px] text-ink-mute">{factor.name}</span>
              <span className={`font-mono text-[10.5px] tabular ${factorTone(factor.score)}`}>
                {factor.score.toFixed(2)}
              </span>
            </div>
            <div className="h-1 overflow-hidden rounded-full bg-bg-elevated">
              <div
                className={`h-full ${factor.score >= 0 ? 'bg-bull' : 'bg-bear'}`}
                style={{ width: `${Math.round(Math.abs(factor.score) * 100)}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function MissingDataBlock({ items }: { items: string[] }) {
  if (items.length === 0) return null
  return (
    <div className="border-b border-line px-2.5 py-1.5">
      <div className="mb-1 flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-amber-flag">
        <IconClock className="h-3 w-3" />
        Missing data
      </div>
      <div className="space-y-1">
        {items.map((item) => (
          <div key={item} className="truncate text-[11px] text-ink-faint">
            {item}
          </div>
        ))}
      </div>
    </div>
  )
}

function StrategyBlock({
  strategies,
  isLoading,
  onToggle,
  onWeight,
}: {
  strategies: Array<{ name: string; enabled: boolean; weight: number }>
  isLoading: boolean
  onToggle: (name: string, enabled: boolean) => void
  onWeight: (name: string, weight: number) => void
}) {
  return (
    <details className="px-2.5 py-1.5">
      <summary className="flex cursor-pointer items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-ink-faint hover:text-ink">
        <IconSettings className="h-3 w-3" />
        Strategy weights
      </summary>
      <div className="mt-2 space-y-1.5">
        {isLoading && <div className="skeleton h-8 rounded-md" />}
        {strategies.slice(0, 8).map((strategy) => (
          <div key={strategy.name} className="grid grid-cols-[1fr_auto_auto] items-center gap-2 text-[11px]">
            <label className="flex min-w-0 items-center gap-1.5">
              <input
                type="checkbox"
                checked={strategy.enabled}
                onChange={(event) => onToggle(strategy.name, event.target.checked)}
                className="rounded border-line bg-bg-elevated accent-brand"
              />
              <span className="truncate text-ink-mute">{strategy.name}</span>
            </label>
            <input
              type="number"
              min="0"
              max="5"
              step="0.05"
              value={strategy.weight}
              onChange={(event) => {
                const next = Number(event.target.value)
                if (Number.isFinite(next)) onWeight(strategy.name, next)
              }}
              className="w-16 rounded border border-line bg-bg-elevated px-1.5 py-0.5 font-mono text-[11px] tabular text-ink focus:border-brand/50 focus:outline-none"
            />
            {strategy.enabled && <IconCheck className="h-3 w-3 text-bull" />}
          </div>
        ))}
      </div>
    </details>
  )
}

function PriceCell({
  label,
  value,
  tone = 'text-ink',
  suffix = '',
}: {
  label: string
  value: number
  tone?: string
  suffix?: string
}) {
  return (
    <div className="flex flex-col rounded border border-line/70 bg-bg-elevated/40 px-2 py-1.5">
      <span className="text-[10px] uppercase tracking-wider text-ink-faint">{label}</span>
      <span className={tone}>{formatNumber(value)}{suffix}</span>
    </div>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-bg-raised/60 px-2.5 py-1.5">
      <div className="text-[10px] uppercase tracking-wider text-ink-faint">{label}</div>
      <div className="font-mono text-[11px] tabular text-ink">{value}</div>
    </div>
  )
}

function numberMetric(metrics: Record<string, unknown>, key: string): number | null {
  const value = metrics[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function factorTone(score: number): string {
  if (score > 0.05) return 'text-bull'
  if (score < -0.05) return 'text-bear'
  return 'text-ink-faint'
}

function formatPanelError(err: unknown): string {
  if (err && typeof err === 'object' && 'message' in err) {
    return String((err as { message: unknown }).message)
  }
  return String(err)
}
