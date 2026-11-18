import { Logo } from './Logo'
import { SearchCommand } from './SearchCommand'
type Props = {
  onSelectTicker: (ticker: string) => void
  workspace: 'Research' | 'Trading'
  onWorkspace: (workspace: 'Research' | 'Trading') => void
}

export function TopBar({ onSelectTicker, workspace, onWorkspace }: Props) {
  return (
    <header className="sticky top-0 z-40 border-b border-line bg-bg/90 backdrop-blur-md">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 py-1.5 sm:h-11 sm:flex-nowrap">
        <Logo />
        <nav aria-label="Workspace" className="flex items-center gap-1">
          {(['Research', 'Trading'] as const).map(item => (
            <button key={item} aria-pressed={workspace === item} onClick={() => onWorkspace(item)}
              className={`rounded px-2.5 py-1 text-[12px] font-medium ${workspace === item
                ? 'bg-bg-elevated text-ink-bright' : 'text-ink-mute hover:text-ink'}`}>{item}</button>
          ))}
        </nav>
        <div className="w-full min-w-0 sm:ml-auto sm:w-auto"><SearchCommand onSelect={onSelectTicker} /></div>
      </div>
    </header>
  )
}
