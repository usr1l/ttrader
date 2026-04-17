export type TickerInfo = {
  ticker: string
  name: string
  exchange: string
  currency: string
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
}

export type OptionsChain = {
  ticker: string
  expiration: string
  calls: OptionContract[]
  puts: OptionContract[]
}

export type RangeKey = '1D' | '5D' | '1M' | '3M' | '6M' | 'YTD' | '1Y' | '5Y'

export type RangeSpec = {
  key: RangeKey
  label: string
  period: string
  interval: string
}
