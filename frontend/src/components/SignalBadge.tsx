import type { Signal } from '../types'

type Props = {
  signal: Signal
}

export function SignalBadge({ signal }: Props) {
  const color =
    signal.direction === 'LONG' ? 'bg-emerald-600/20 text-emerald-300' : signal.direction === 'SHORT' ? 'bg-rose-600/20 text-rose-300' : 'bg-slate-600/20 text-slate-200'

  return (
    <div className={`rounded-md px-3 py-2 text-xs ${color}`}>
      <div className="font-semibold">{signal.strategy_name}</div>
      <div>
        {signal.direction} - {(signal.confidence * 100).toFixed(0)}%
      </div>
    </div>
  )
}
