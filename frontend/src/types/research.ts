import type { OptionsChain } from '../types'

export type MarketSession = 'premarket' | 'regular' | 'after_hours' | 'overnight'
export type SessionCandle = {
  timestamp: string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
  session: MarketSession
}
export type SessionHistory = {
  ticker: string
  candles: SessionCandle[]
  retrieved_at: string
  latest_observation_at: string | null
  last_regular: SessionCandle | null
  last_extended: SessionCandle | null
  session_counts: Record<MarketSession, number>
  overnight_status: 'observed' | 'not_supplied'
  source: string
  delay: string
  notes: string[]
}

export type SourceStatus = {
  dataset: string
  source_url: string
  status: string
  first_seen_at: string
  retrieved_at: string
  published_at: string | null
  coverage_start: string | null
  coverage_end: string | null
  error: string | null
}

export type ShortInterestPoint = {
  version_id: number | null
  settlement_date: string
  shares_short: number
  previous_shares_short: number | null
  average_daily_volume: number | null
  days_to_cover: number | null
  revision: boolean
}

export type ShortVolumePoint = {
  version_id: number | null
  trade_date: string
  short_volume: number
  short_exempt_volume: number
  total_volume: number
  short_ratio: number | null
  markets: string
}

export type ShortActivity = {
  ticker: string
  short_interest: ShortInterestPoint[]
  short_volume: ShortVolumePoint[]
  sources: SourceStatus[]
  notes: string[]
}

export type FailPoint = {
  settlement_date: string
  cusip: string
  quantity: number
  change: number | null
  percentile: number | null
  baseline_count: number
  version_id: number | null
  reference_price: number | null
}

export type Fails = {
  ticker: string
  cusips: string[]
  selected_cusip: string | null
  records: FailPoint[]
  sources: SourceStatus[]
  notes: string[]
}

export type RefreshResult = {
  ticker: string
  results: Array<{ dataset: string; status: string; rows?: number; error?: string }>
}

export type OptionsActivity = OptionsChain & {
  retrieved_at: string
  source: string
  delay: string
  is_live: boolean
  open_interest_date: string | null
  call_volume: number | null
  put_volume: number | null
  put_call_ratio: number | null
  contracts_with_volume: number
  contract_count: number
  notes: string[]
}

export type FailEventStudy = {
  ticker: string
  offset: number
  counting: 'calendar' | 'sessions'
  horizon: number
  baseline_count: number
  mean_excess_return_pct: number | null
  baseline_mean_excess_return_pct: number | null
  events: Array<{
    settlement_date: string
    anchor_date: string
    end_date: string
    quantity: number
    ticker_return_pct: number
    spy_return_pct: number
    excess_return_pct: number
  }>
  notes: string[]
}
