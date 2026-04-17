import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'
import type { RangeSpec } from '../types'

export function useSearch(query: string) {
  return useQuery({
    queryKey: ['search', query],
    queryFn: () => api.search(query),
    enabled: query.trim().length > 0,
    staleTime: 60_000,
  })
}

export function useQuote(ticker: string | null) {
  return useQuery({
    queryKey: ['quote', ticker],
    queryFn: () => api.quote(ticker as string),
    enabled: !!ticker,
    refetchInterval: 15_000,
  })
}

export function useHistory(ticker: string | null, range: RangeSpec) {
  return useQuery({
    queryKey: ['history', ticker, range.period, range.interval],
    queryFn: () => api.history(ticker as string, range.period, range.interval),
    enabled: !!ticker,
    staleTime: 30_000,
  })
}

export function useSignals(ticker: string | null) {
  return useQuery({
    queryKey: ['signals', ticker],
    queryFn: () => api.signals(ticker as string),
    enabled: !!ticker,
    staleTime: 60_000,
  })
}
