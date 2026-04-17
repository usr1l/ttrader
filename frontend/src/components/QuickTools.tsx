import type { ReactNode } from 'react'
import {
  IconActivity,
  IconBell,
  IconBookmark,
  IconCandle,
  IconLayers,
  IconTrendUp,
} from './icons'

type Tool = {
  label: string
  hint: string
  icon: ReactNode
  accent?: string
}

const TOOLS: Tool[] = [
  {
    label: 'Add alert',
    hint: 'Price or indicator',
    icon: <IconBell className="h-4 w-4" />,
  },
  {
    label: 'Compare',
    hint: 'Overlay tickers',
    icon: <IconLayers className="h-4 w-4" />,
  },
  {
    label: 'Backtest',
    hint: 'Strategy runner',
    icon: <IconActivity className="h-4 w-4" />,
    accent: 'text-brand',
  },
  {
    label: 'Indicators',
    hint: 'EMA, RSI, MACD…',
    icon: <IconCandle className="h-4 w-4" />,
  },
  {
    label: 'Screener',
    hint: 'Filter the market',
    icon: <IconTrendUp className="h-4 w-4" />,
  },
  {
    label: 'Save layout',
    hint: 'Snapshot this view',
    icon: <IconBookmark className="h-4 w-4" />,
  },
]

export function QuickTools() {
  return (
    <div className="rounded-lg border border-line bg-bg-raised/60">
      <div className="flex items-center justify-between border-b border-line px-3 py-2">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-wider text-ink">
          Tools
        </h3>
      </div>
      <div className="grid grid-cols-2 gap-px bg-line-muted">
        {TOOLS.map((t) => (
          <button
            key={t.label}
            className="flex flex-col items-start gap-1 bg-bg-raised/60 px-3 py-3 text-left transition-colors hover:bg-bg-hover/70"
          >
            <span
              className={`flex h-7 w-7 items-center justify-center rounded-md border border-line bg-bg-elevated ${
                t.accent ?? 'text-ink-mute'
              }`}
            >
              {t.icon}
            </span>
            <div>
              <div className="text-[12px] font-medium text-ink-bright">
                {t.label}
              </div>
              <div className="text-[10.5px] text-ink-faint">{t.hint}</div>
            </div>
          </button>
        ))}
      </div>
    </div>
  )
}
