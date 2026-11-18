import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { researchApi } from '../lib/researchApi'
import { api } from '../lib/api'

export function useSessionHistory(ticker: string, interval: string) {
  return useQuery({ queryKey: ['sessions', ticker, interval], queryFn: () => researchApi.sessions(ticker, interval),
    staleTime: 30_000, refetchInterval: 30_000 })
}

export function useShortActivity(ticker: string, publicBy: string | null = null) {
  return useQuery({
    queryKey: ['research', ticker, 'short', publicBy],
    queryFn: () => researchApi.shortActivity(ticker, publicBy),
    refetchInterval: publicBy ? false : 60_000,
  })
}

export function useFails(ticker: string, cusip?: string, publicBy: string | null = null) {
  return useQuery({
    queryKey: ['research', ticker, 'fails', cusip, publicBy],
    queryFn: () => researchApi.fails(ticker, cusip, publicBy),
    refetchInterval: publicBy ? false : 60_000,
  })
}

export function usePublicRefresh(ticker: string, datasets: string[]) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => researchApi.refresh(ticker, datasets),
    onSuccess: () => client.invalidateQueries({ queryKey: ['research', ticker] }),
  })
}

export function useFailsImport(ticker: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => researchApi.importFails(ticker, file),
    onSuccess: () => client.invalidateQueries({ queryKey: ['research', ticker] }),
  })
}

export function useOptionExpirations(ticker: string) {
  return useQuery({ queryKey: ['expirations', ticker], queryFn: () => api.optionExpirations(ticker), staleTime: 300_000 })
}

export function useOptionsActivity(ticker: string, expiration: string | undefined) {
  return useQuery({
    queryKey: ['options-activity', ticker, expiration],
    queryFn: () => researchApi.options(ticker, expiration as string),
    enabled: !!expiration, refetchInterval: 60_000, staleTime: 30_000,
  })
}
