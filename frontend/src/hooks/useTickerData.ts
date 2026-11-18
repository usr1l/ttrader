import { useQuery } from '@tanstack/react-query'
import { api } from '../lib/api'

type HistoryRequest = {
  period: string
  interval: string
  requestInterval?: string
}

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

export function useIdentifiers(ticker: string | null) {
  return useQuery({
    queryKey: ['identifiers', ticker],
    queryFn: () => api.identifiers(ticker as string),
    enabled: !!ticker,
    staleTime: 6 * 60 * 60 * 1000,
  })
}

export function useHistory(ticker: string | null, request: HistoryRequest) {
  const providerInterval = request.requestInterval ?? request.interval
  return useQuery({
    queryKey: ['history', ticker, request.period, providerInterval],
    queryFn: () => api.history(ticker as string, request.period, providerInterval),
    enabled: !!ticker,
    staleTime: 30_000,
    // Hold the outgoing candles while the selected interval loads.
    placeholderData: (previous, query) => query?.queryKey[1] === ticker ? previous : undefined,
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
