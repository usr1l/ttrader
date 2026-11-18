import axios from 'axios'
import type {
  OptionsChain,
  PriceCandle,
  Quote,
  SecurityIdentifiers,
  Signal,
  StockForecast,
  StrategyConfig,
  TickerInfo,
  TrainingRun,
} from '../types'

const baseURL = import.meta.env.VITE_API_BASE_URL ?? '/api'
const DEV_TRIGGER_TIMEOUT_MS = 180_000

export const http = axios.create({
  baseURL,
  timeout: 20_000,
})

export type UnusualOption = {
  ticker: string
  as_of: string
  contract_symbol: string
  expiration: string
  strike: number
  side: 'call' | 'put'
  volume: number | null
  open_interest: number | null
  volume_status: 'reported' | 'missing' | 'legacy_ambiguous_zero'
  open_interest_status: 'reported' | 'missing' | 'legacy_ambiguous_zero'
  vol_oi_ratio: number | null
  iv: number | null
  iv_z: number | null
  spot_price: number | null
  reasons: string[]
  score: number
}

export type UnusualTrendingRow = {
  ticker: string
  hits: number
  score_sum: number
  latest_as_of: string | null
}

export type BackfillResult = {
  tickers_run: number
  equity_rows_total: number
  options_rows_total: number
  per_ticker: Array<{
    ticker: string
    equity_inserted: number
    equity_error: string | null
    options_inserted?: number
    options_error?: string | null
  }>
}

export type SnapshotResult = {
  tickers_run: number
  contracts_written: number
  flagged_inserted: number
  errors: number
  per_ticker: Array<{
    ticker: string
    contracts_written: number
    flagged_inserted: number
    error: string | null
  }>
}

export type CompactResult = {
  results: Array<{ kind: string; partitions_written: number; rows_moved: number }>
}

export const api = {
  search: async (q: string): Promise<TickerInfo[]> => {
    if (!q.trim()) return []
    const { data } = await http.get<TickerInfo[]>('/stocks/search', { params: { q } })
    return data
  },
  quote: async (ticker: string): Promise<Quote> => {
    const { data } = await http.get<Quote>(`/stocks/${ticker}/quote`)
    return data
  },
  identifiers: async (ticker: string): Promise<SecurityIdentifiers> => {
    const { data } = await http.get<SecurityIdentifiers>(`/stocks/${ticker}/identifiers`)
    return data
  },
  history: async (ticker: string, period: string, interval: string): Promise<PriceCandle[]> => {
    const { data } = await http.get<PriceCandle[]>(`/stocks/${ticker}/history`, {
      params: { period, interval },
    })
    return data
  },
  signals: async (ticker: string): Promise<Signal[]> => {
    const { data } = await http.get<Signal[]>(`/signals/${ticker}`)
    return data
  },
  forecast: async (ticker: string): Promise<StockForecast> => {
    const { data } = await http.get<StockForecast>(`/stocks/${ticker}/forecast`)
    return data
  },
  optionExpirations: async (ticker: string): Promise<string[]> => {
    const { data } = await http.get<string[]>(`/options/${ticker}/expirations`)
    return data
  },
  optionsChain: async (ticker: string, expiration?: string): Promise<OptionsChain> => {
    const { data } = await http.get<OptionsChain>(`/options/${ticker}/chain`, {
      params: expiration ? { expiration } : undefined,
    })
    return data
  },

  // --- Phase 5a options flow / unusual ---
  unusualForTicker: async (ticker: string, sinceDays = 7, limit = 50): Promise<UnusualOption[]> => {
    const { data } = await http.get<UnusualOption[]>(`/options/${ticker}/unusual`, {
      params: { since_days: sinceDays, limit },
    })
    return data
  },
  unusualTrending: async (sinceDays = 1, limit = 10): Promise<UnusualTrendingRow[]> => {
    const { data } = await http.get<UnusualTrendingRow[]>('/options/unusual/trending', {
      params: { since_days: sinceDays, limit },
    })
    return data
  },

  // --- Dev-only triggers ---
  runBackfill: async (tickers: string[], years = 1, options = false): Promise<BackfillResult> => {
    const { data } = await http.post<BackfillResult>('/options/backfill/run', {
      tickers,
      years,
      options,
    }, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  startTrainingRun: async (
    ticker: string,
    years = 2,
    includeOptions = true,
    publish = true,
  ): Promise<TrainingRun> => {
    const { data } = await http.post<TrainingRun>('/training/runs', {
      ticker,
      years,
      include_options: includeOptions,
      publish,
    }, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  trainingRun: async (runId: number): Promise<TrainingRun> => {
    const { data } = await http.get<TrainingRun>(`/training/runs/${runId}`)
    return data
  },
  strategies: async (): Promise<StrategyConfig[]> => {
    const { data } = await http.get<StrategyConfig[]>('/strategies')
    return data
  },
  updateStrategy: async (
    name: string,
    payload: Partial<Pick<StrategyConfig, 'weight' | 'enabled' | 'parameters'>>,
  ): Promise<StrategyConfig> => {
    const { data } = await http.put<StrategyConfig>(`/strategies/${name}`, payload)
    return data
  },
  runSnapshot: async (): Promise<SnapshotResult> => {
    const { data } = await http.post<SnapshotResult>('/options/snapshot/run', null, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  runCompact: async (): Promise<CompactResult> => {
    const { data } = await http.post<CompactResult>('/options/compact/run', null, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  runSentimentScrape: async (): Promise<unknown> => {
    const { data } = await http.post('/sentiment/scrape/reddit', null, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  runSentimentPipeline: async (): Promise<unknown> => {
    const { data } = await http.post('/sentiment/pipeline/run', null, {
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
  runSentimentRollup: async (): Promise<unknown> => {
    const { data } = await http.post('/sentiment/rollup/run', null, {
      params: { window: 'all' },
      timeout: DEV_TRIGGER_TIMEOUT_MS,
    })
    return data
  },
}
