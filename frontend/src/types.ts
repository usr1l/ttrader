export type TickerInfo = {
  ticker: string
  name: string
  exchange: string
  currency: string
}

export type SecurityIdentifiers = {
  ticker: string
  name: string | null
  exchange: string | null
  currency: string | null
  country: string | null
  sector: string | null
  security_type: string | null
  cik: string | null
  isin: string | null
  figi: string | null
  sources: string[]
}

export type Quote = {
  ticker: string
  exchange?: string | null
  price: number
  previous_close: number
  change: number
  change_percent: number
  volume: number
  timestamp: string
}

export type PriceCandle = {
  timestamp: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export type Direction = 'LONG' | 'SHORT' | 'NEUTRAL'
export type Timeframe = 'SHORT_TERM' | 'LONG_TERM'

export type Signal = {
  id: number
  ticker: string
  strategy_name: string
  direction: Direction
  confidence: number
  entry_price: number
  target_price: number
  stop_loss: number
  timeframe: Timeframe
  metadata: Record<string, unknown>
  created_at: string
}

export type OptionContract = {
  contract_symbol: string
  strike: number
  last_price: number | null
  bid: number | null
  ask: number | null
  volume: number | null
  open_interest: number | null
  implied_volatility: number | null
  in_the_money: boolean | null
  last_trade_at?: string | null
}

export type OptionsChain = {
  ticker: string
  expiration: string
  calls: OptionContract[]
  puts: OptionContract[]
}

export type CandleIntervalKey =
  | '1s'
  | '1m'
  | '2m'
  | '5m'
  | '15m'
  | '30m'
  | '1h'
  | '1d'
  | '5d'
  | '1wk'
  | '1mo'
  | '3mo'

export type CandleIntervalSpec = {
  key: CandleIntervalKey
  label: string
  period: string
  interval: string
  requestInterval?: string
  aggregateTradingDays?: number
  available: boolean
  unavailableReason?: string
}

export type ProviderStatus = {
  provider: string
  configured: boolean
  options_history_available: boolean
  entitlement_status: 'available' | 'missing_key' | 'disabled' | 'unknown' | 'error'
  messages: string[]
}

export type TrainingRunStatus = 'queued' | 'running' | 'completed' | 'failed' | 'blocked'

export type TrainingRun = {
  id: number
  ticker: string
  status: TrainingRunStatus
  years: number
  provider: string
  started_at: string | null
  finished_at: string | null
  missing_data: string[]
  metrics: Record<string, unknown>
  selected_model_id: number | null
  error_message: string | null
  provider_status: ProviderStatus | null
  created_at: string
  updated_at: string
}

export type ForecastLineStyle = 'solid' | 'dashed' | 'dotted'

export type ForecastLine = {
  key: string
  label: string
  price: number
  color: string
  style: ForecastLineStyle
  description: string
}

export type ForecastTradeSetup = {
  direction: Direction
  entry_price: number
  buy_zone_low: number
  buy_zone_high: number
  target_price: number
  stop_loss: number
  exit_price: number
  reward_risk: number
  confidence: number
  position_size_note: string
}

export type ForecastFactor = {
  name: string
  value: number
  score: number
  direction: Direction
  description: string
}

export type ForecastModelStatus = {
  status: 'ready' | 'no_model' | 'blocked' | 'stale' | 'error'
  model_id: number | null
  ticker: string
  trained_at: string | null
  provider: string | null
  metrics: Record<string, unknown>
  missing_data: string[]
  message: string
}

export type StockForecast = {
  ticker: string
  as_of: string
  model_status: ForecastModelStatus
  lines: ForecastLine[]
  trade_setup: ForecastTradeSetup | null
  factors: ForecastFactor[]
}

export type StrategyConfig = {
  id: number
  name: string
  weight: number
  enabled: boolean
  parameters: Record<string, unknown>
  backtest_win_rate: number
  backtest_profit_factor: number
  last_backtested: string | null
}
