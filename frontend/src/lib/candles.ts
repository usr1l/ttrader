import type { PriceCandle } from '../types'

export function aggregateTradingDayCandles(
  candles: PriceCandle[],
  tradingDays: number,
): PriceCandle[] {
  if (!Number.isInteger(tradingDays) || tradingDays < 2) return candles

  const sorted = [...candles].sort(
    (a, b) => new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime(),
  )
  const aggregated: PriceCandle[] = []

  for (let index = 0; index < sorted.length; index += tradingDays) {
    const bucket = sorted.slice(index, index + tradingDays)
    const first = bucket[0]
    const last = bucket[bucket.length - 1]
    if (!first || !last) continue

    aggregated.push({
      timestamp: first.timestamp,
      open: first.open,
      high: Math.max(...bucket.map((candle) => candle.high)),
      low: Math.min(...bucket.map((candle) => candle.low)),
      close: last.close,
      volume: bucket.reduce((total, candle) => total + candle.volume, 0),
    })
  }

  return aggregated
}
