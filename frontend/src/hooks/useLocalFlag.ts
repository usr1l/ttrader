import { useCallback, useEffect, useState } from 'react'

// Boolean UI state that should survive a reload — rail collapse, panel
// collapse. Mirrors the storage idiom in usePinned/useRecent.
export function useLocalFlag(key: string, fallback: boolean) {
  const [value, setValue] = useState<boolean>(() => {
    try {
      const raw = localStorage.getItem(`ttrader.${key}`)
      return raw === null ? fallback : raw === '1'
    } catch {
      return fallback
    }
  })

  useEffect(() => {
    try {
      localStorage.setItem(`ttrader.${key}`, value ? '1' : '0')
    } catch {
      /* ignore */
    }
  }, [key, value])

  const toggle = useCallback(() => setValue((v) => !v), [])
  return [value, toggle, setValue] as const
}
