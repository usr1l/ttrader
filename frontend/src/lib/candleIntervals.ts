import type { CandleIntervalSpec } from '../types'

export const CANDLE_INTERVALS: CandleIntervalSpec[] = [
  {
    key: '1s',
    label: '1s',
    period: '1d',
    interval: '1s',
    available: false,
    unavailableReason: 'Requires a tick-data provider',
  },
  { key: '1m', label: '1m', period: '7d', interval: '1m', available: true },
  { key: '2m', label: '2m', period: '60d', interval: '2m', available: true },
  { key: '5m', label: '5m', period: '60d', interval: '5m', available: true },
  { key: '15m', label: '15m', period: '60d', interval: '15m', available: true },
  { key: '30m', label: '30m', period: '60d', interval: '30m', available: true },
  { key: '1h', label: '1h', period: '2y', interval: '1h', available: true },
  { key: '1d', label: '1D', period: 'max', interval: '1d', available: true },
  {
    key: '5d',
    label: '5D',
    period: 'max',
    interval: '5d',
    requestInterval: '1d',
    aggregateTradingDays: 5,
    available: true,
  },
  { key: '1wk', label: '1W', period: 'max', interval: '1wk', available: true },
  { key: '1mo', label: '1M', period: 'max', interval: '1mo', available: true },
  { key: '3mo', label: '3M', period: 'max', interval: '3mo', available: true },
]

export const DEFAULT_CANDLE_INTERVAL = CANDLE_INTERVALS[7]

export const STATS_HISTORY = { period: '1y', interval: '1d' } as const
