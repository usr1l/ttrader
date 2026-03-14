export type Candle = {
  timestamp: string
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export type Quote = {
  ticker: string
  price: number
  previous_close: number
  change: number
  change_percent: number
  volume: number
  timestamp: string
}

export type TickerInfo = {
  ticker: string
  name: string
  exchange: string
  currency: string
}

export type Signal = {
  id: number
  ticker: string
  strategy_name: string
  direction: 'LONG' | 'SHORT' | 'NEUTRAL'
  confidence: number
  entry_price: number
  target_price: number
  stop_loss: number
  timeframe: 'SHORT_TERM' | 'LONG_TERM'
  metadata: Record<string, unknown>
  created_at: string
}
