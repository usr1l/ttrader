import type { RangeSpec } from '../types'

export const RANGES: RangeSpec[] = [
  { key: '1D', label: '1D', period: '1d', interval: '5m' },
  { key: '5D', label: '5D', period: '5d', interval: '30m' },
  { key: '1M', label: '1M', period: '1mo', interval: '1h' },
  { key: '3M', label: '3M', period: '3mo', interval: '1d' },
  { key: '6M', label: '6M', period: '6mo', interval: '1d' },
  { key: 'YTD', label: 'YTD', period: 'ytd', interval: '1d' },
  { key: '1Y', label: '1Y', period: '1y', interval: '1d' },
  { key: '5Y', label: '5Y', period: '5y', interval: '1wk' },
]

export const DEFAULT_RANGE = RANGES[2] // 1M
