import { useQuery } from '@tanstack/react-query'
import { stockApi } from '../services/api'

export const useSearchTicker = (query: string) =>
  useQuery({
    queryKey: ['ticker-search', query],
    queryFn: () => stockApi.search(query),
    enabled: query.trim().length > 0,
    staleTime: 30_000,
  })

export const useQuote = (ticker: string) =>
  useQuery({
    queryKey: ['quote', ticker],
    queryFn: () => stockApi.quote(ticker),
    enabled: Boolean(ticker),
    refetchInterval: 20_000,
  })

export const useHistory = (ticker: string, period = '1mo', interval = '15m') =>
  useQuery({
    queryKey: ['history', ticker, period, interval],
    queryFn: () => stockApi.history(ticker, period, interval),
    enabled: Boolean(ticker),
    refetchInterval: 60_000,
  })

export const useSignals = (ticker: string) =>
  useQuery({
    queryKey: ['signals', ticker],
    queryFn: () => stockApi.signals(ticker),
    enabled: Boolean(ticker),
    refetchInterval: 30_000,
  })
