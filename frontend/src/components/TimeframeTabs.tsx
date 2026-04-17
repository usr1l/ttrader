import { RANGES } from '../lib/ranges'
import type { RangeKey, RangeSpec } from '../types'

type Props = {
  value: RangeKey
  onChange: (range: RangeSpec) => void
}

export function TimeframeTabs({ value, onChange }: Props) {
  return (
    <div className="flex items-center gap-0.5 rounded-md border border-line bg-bg-elevated/60 p-0.5">
      {RANGES.map((r) => {
        const active = r.key === value
        return (
          <button
            key={r.key}
            onClick={() => onChange(r)}
            className={`rounded px-2.5 py-1 text-[11.5px] font-semibold transition-colors ${
              active
                ? 'bg-brand/15 text-brand'
                : 'text-ink-mute hover:bg-bg-hover hover:text-ink'
            }`}
          >
            {r.label}
          </button>
        )
      })}
    </div>
  )
}
