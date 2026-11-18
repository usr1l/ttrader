import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { StrategyConfig } from '../types'

export function useForecast(ticker: string | null) {
  return useQuery({
    queryKey: ['forecast', ticker],
    queryFn: () => api.forecast(ticker as string),
    enabled: !!ticker,
    refetchInterval: 30_000,
  })
}

export function useTrainingRun(ticker: string | null) {
  const [runId, setRunId] = useState<number | null>(null)
  const queryClient = useQueryClient()
  const runQuery = useQuery({
    queryKey: ['training-run', runId],
    queryFn: () => api.trainingRun(runId as number),
    enabled: runId !== null,
    refetchInterval: runId !== null ? 2500 : false,
  })
  const mutation = useMutation({
    mutationFn: ({
      years,
      includeOptions,
      publish,
    }: {
      years: number
      includeOptions: boolean
      publish: boolean
    }) => api.startTrainingRun(ticker as string, years, includeOptions, publish),
    onSuccess: (run) => {
      setRunId(run.id)
    },
  })

  const run = runQuery.data ?? mutation.data ?? null
  const status = run?.status
  useEffect(() => {
    if (!ticker || !run) return
    if (status === 'completed' || status === 'blocked' || status === 'failed') {
      void queryClient.invalidateQueries({ queryKey: ['forecast', ticker] })
      void queryClient.invalidateQueries({ queryKey: ['signals', ticker] })
    }
  }, [queryClient, run, status, ticker])

  return {
    run,
    start: mutation.mutateAsync,
    isStarting: mutation.isPending,
    isPolling: runQuery.isFetching,
    error: mutation.error ?? runQuery.error,
  }
}

export function useStrategies() {
  return useQuery({
    queryKey: ['strategies'],
    queryFn: api.strategies,
    staleTime: 60_000,
  })
}

export function useUpdateStrategy() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({
      name,
      payload,
    }: {
      name: string
      payload: Partial<Pick<StrategyConfig, 'weight' | 'enabled' | 'parameters'>>
    }) => api.updateStrategy(name, payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['strategies'] })
    },
  })
}
