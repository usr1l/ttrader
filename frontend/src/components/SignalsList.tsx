import type { Signal } from '../types'
import { formatNumber } from '../lib/format'
import { IconActivity, IconTrendDown, IconTrendUp } from './icons'

type Props = {
  signals: Signal[]
  isLoading: boolean
}

export function SignalsList({ signals, isLoading }: Props) {
  return (
    <div className="rounded-lg border border-line bg-bg-raised/60">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h3 className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wider text-ink">
          <IconActivity className="h-3.5 w-3.5 text-brand" />
          Signals
        </h3>
        <span className="rounded-full bg-bg-elevated px-1.5 py-0.5 text-[10px] font-medium tabular text-ink-mute">
          {signals.length}
        </span>
      </div>

      <div className="max-h-[300px] overflow-y-auto">
        {isLoading && signals.length === 0 && (
          <div className="space-y-2 p-3">
            {[0, 1].map((i) => (
              <div key={i} className="skeleton h-14 rounded-md" />
            ))}
          </div>
        )}

        {!isLoading && signals.length === 0 && (
          <div className="px-3 py-8 text-center">
            <div className="text-[12px] text-ink-mute">No signals yet</div>
            <div className="mt-1 text-[11px] text-ink-faint">
              Run the scanner to generate signals
            </div>
          </div>
        )}

        {signals.map((s) => (
          <div
            key={s.id}
            className="border-t border-line/70 px-3 py-2.5 first:border-t-0 hover:bg-bg-hover/40"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <DirectionBadge direction={s.direction} />
                <span className="text-[11.5px] font-medium text-ink-bright">
                  {s.strategy_name}
                </span>
              </div>
              <ConfidenceBar value={s.confidence} />
            </div>
            <div className="mt-1.5 grid grid-cols-3 gap-1 font-mono text-[11px] tabular text-ink-mute">
              <PriceRow label="Entry" value={s.entry_price} />
              <PriceRow label="Target" value={s.target_price} tone="text-bull" />
              <PriceRow label="Stop" value={s.stop_loss} tone="text-bear" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function DirectionBadge({ direction }: { direction: Signal['direction'] }) {
  const isLong = direction === 'LONG'
  const isShort = direction === 'SHORT'
  return (
    <span
      className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
        isLong
          ? 'bg-bull-soft text-bull'
          : isShort
            ? 'bg-bear-soft text-bear'
            : 'bg-bg-elevated text-ink-mute'
      }`}
    >
      {isLong ? (
        <IconTrendUp className="h-2.5 w-2.5" />
      ) : isShort ? (
        <IconTrendDown className="h-2.5 w-2.5" />
      ) : null}
      {direction}
    </span>
  )
}

function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100)
  return (
    <div className="flex items-center gap-1.5">
      <div className="h-1 w-12 overflow-hidden rounded-full bg-bg-elevated">
        <div
          className="h-full rounded-full bg-brand"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="tabular font-mono text-[10.5px] text-ink-mute">{pct}%</span>
    </div>
  )
}

function PriceRow({
  label,
  value,
  tone = 'text-ink',
}: {
  label: string
  value: number
  tone?: string
}) {
  return (
    <div className="flex flex-col">
      <span className="text-[10px] uppercase tracking-wider text-ink-faint">
        {label}
      </span>
      <span className={tone}>{formatNumber(value)}</span>
    </div>
  )
}
