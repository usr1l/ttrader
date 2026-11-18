import type { CandleIntervalKey } from '../types'
import type { SessionCandle } from './research'

export type Factors = { rsi: number | null; macd: number | null; signal: number | null; histogram: number | null
  ema20?: number | null; atr14?: number | null; return_pct?: number | null
  drawdown60_pct?: number | null; volatility20_pct?: number | null; relative_volume20?: number | null
}
export type ResearchBar = SessionCandle & {
  listing_id: number
  identity: string
  identity_source: string | null
  volume_status: 'reported' | 'missing' | 'ambiguous_provider_zero'
  version_id: number
  ticker: string
  interval: CandleIntervalKey
  revision: number
  source: string
  basis: string
  first_seen_at: string
  factors: Factors
}

export type ChartWindow = { from: number; to: number }
export type ChartView = {
  listing_id?: number | null
  interval: CandleIntervalKey
  period: string
  session: 'regular' | 'extended'
  mode: 'candle' | 'area'
  from?: number | null
  to?: number | null
  start?: string | null
  end?: string | null
  as_of?: string | null
  indicators?: string[]
}

type Observation = {
  ticker: string
  note: string
  category: string
  scope: 'company' | 'multi' | 'market'
  related_tickers: string[]
  source_urls: string[]
  event_date?: string | null
  event_at?: string | null
  view: ChartView
}
export type JournalDraft = Observation & {
  request_id?: string
  expected_revision?: number
  bar_version_id?: number | null
  attachments?: {filename: string; content_base64: string}[]
}
export type JournalEntry = Observation & {
  id: number
  listing_id: number
  revision: number
  saved_bar: ResearchBar | null
  latest_bar: ResearchBar | null
  attachments: {filename: string; sha256: string; size: number; url: string}[]
  created_at: string
  edited_at: string | null
}
export type TrackedSecurity = {ticker: string; active: boolean}
