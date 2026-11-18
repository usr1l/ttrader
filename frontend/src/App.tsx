import { useEffect, useState } from 'react'
import { TopBar } from './components/TopBar'
import { ObservationWorkspace } from './components/research/ObservationWorkspace'
import { TradingDesk } from './TradingDesk'
import { useRecent } from './hooks/useRecent'
import type { JournalEntry } from './types/journal'

function lastSecurity() {
  try { return localStorage.getItem('ttrader.last-security') || 'GME' }
  catch { return 'GME' }
}

export default function App() {
  const [ticker, setTicker] = useState(lastSecurity)
  const [workspace, setWorkspace] = useState<'Research' | 'Trading'>('Research')
  const [initialEntry, setInitialEntry] = useState<JournalEntry | null>(null)
  const { push } = useRecent()
  useEffect(() => {
    document.title = `${ticker} · ${workspace} · ttrader`
    push(ticker)
    try { localStorage.setItem('ttrader.last-security', ticker) } catch { /* Storage unavailable. */ }
  }, [ticker, workspace, push])

  function selectTicker(symbol: string) {
    setInitialEntry(null)
    setTicker(symbol)
  }

  return <div className="flex h-dvh flex-col overflow-hidden text-ink">
    <TopBar onSelectTicker={selectTicker} workspace={workspace} onWorkspace={setWorkspace} />
    {workspace === 'Trading'
      ? <TradingDesk key={ticker} ticker={ticker} setTicker={selectTicker} />
      : <ObservationWorkspace key={ticker} ticker={ticker} onTicker={selectTicker}
          initialEntry={initialEntry} onOpenRelated={entry => {
            setInitialEntry(entry)
            setTicker(entry.ticker)
          }} />}
  </div>
}
