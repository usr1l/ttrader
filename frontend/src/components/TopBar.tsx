import { Logo } from './Logo'
import { SearchCommand } from './SearchCommand'
import { IconBell, IconLayers, IconSettings } from './icons'

type Props = {
  onSelectTicker: (ticker: string) => void
}

const NAV = [
  { label: 'Markets', active: false },
  { label: 'Chart', active: true },
  { label: 'Screener', active: false },
  { label: 'Signals', active: false },
  { label: 'Options', active: false },
]

export function TopBar({ onSelectTicker }: Props) {
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-bg/90 backdrop-blur-md">
      <div className="flex h-14 items-center gap-6 px-4 sm:px-6">
        <Logo />

        <nav className="hidden items-center gap-1 md:flex">
          {NAV.map((item) => (
            <button
              key={item.label}
              className={`rounded-md px-3 py-1.5 text-[13px] font-medium transition-colors ${
                item.active
                  ? 'bg-bg-elevated text-ink-bright'
                  : 'text-ink-mute hover:bg-bg-raised hover:text-ink'
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="flex flex-1 items-center justify-end gap-2">
          <div className="hidden min-w-0 flex-1 justify-end sm:flex">
            <SearchCommand onSelect={onSelectTicker} />
          </div>
          <button
            className="flex h-9 w-9 items-center justify-center rounded-md border border-line text-ink-mute transition-colors hover:border-line-strong hover:bg-bg-raised hover:text-ink"
            title="Layouts"
          >
            <IconLayers className="h-4 w-4" />
          </button>
          <button
            className="relative flex h-9 w-9 items-center justify-center rounded-md border border-line text-ink-mute transition-colors hover:border-line-strong hover:bg-bg-raised hover:text-ink"
            title="Alerts"
          >
            <IconBell className="h-4 w-4" />
            <span className="absolute right-[8px] top-[8px] h-1.5 w-1.5 rounded-full bg-brand" />
          </button>
          <button
            className="hidden h-9 w-9 items-center justify-center rounded-md border border-line text-ink-mute transition-colors hover:border-line-strong hover:bg-bg-raised hover:text-ink md:flex"
            title="Settings"
          >
            <IconSettings className="h-4 w-4" />
          </button>
        </div>
      </div>
      <div className="border-t border-line bg-bg/95 px-4 py-1.5 sm:hidden">
        <SearchCommand onSelect={onSelectTicker} />
      </div>
    </header>
  )
}
