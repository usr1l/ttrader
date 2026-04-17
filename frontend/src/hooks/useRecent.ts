import { useCallback, useEffect, useState } from 'react'

const KEY = 'ttrader.recent-tickers'
const MAX = 8

function load(): string[] {
  try {
    const raw = localStorage.getItem(KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return []
    return parsed.filter((v): v is string => typeof v === 'string').slice(0, MAX)
  } catch {
    return []
  }
}

export function useRecent() {
  const [tickers, setTickers] = useState<string[]>(() => load())

  useEffect(() => {
    try {
      localStorage.setItem(KEY, JSON.stringify(tickers))
    } catch {
      /* ignore */
    }
  }, [tickers])

  const push = useCallback((ticker: string) => {
    setTickers((prev) => {
      const t = ticker.toUpperCase()
      const next = [t, ...prev.filter((p) => p !== t)].slice(0, MAX)
      return next
    })
  }, [])

  const clear = useCallback(() => setTickers([]), [])

  return { recent: tickers, push, clear }
}
