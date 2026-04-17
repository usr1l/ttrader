import { useCallback, useEffect, useState } from 'react'

const KEY = 'ttrader.pinned-tickers'

function load(): string[] {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return ['AAPL', 'NVDA', 'MSFT', 'TSLA', 'SPY']
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return []
    return parsed.filter((v): v is string => typeof v === 'string')
  } catch {
    return []
  }
}

export function usePinned() {
  const [pinned, setPinned] = useState<string[]>(() => load())

  useEffect(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(pinned))
    } catch {
      /* ignore */
    }
  }, [pinned])

  const toggle = useCallback((ticker: string) => {
    setPinned((prev) => {
      const t = ticker.toUpperCase()
      if (prev.includes(t)) return prev.filter((p) => p !== t)
      return [t, ...prev].slice(0, 20)
    })
  }, [])

  const isPinned = useCallback(
    (ticker: string) => pinned.includes(ticker.toUpperCase()),
    [pinned],
  )

  return { pinned, toggle, isPinned }
}
