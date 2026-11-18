import type { PriceCandle } from '../types'

export function wilderRsi(candles: PriceCandle[], length = 14): number | null {
  if (candles.length <= length) return null
  let gain = 0, loss = 0
  for (let i = 1; i < candles.length; i++) {
    const delta = candles[i].close - candles[i - 1].close
    if (i <= length) {
      gain += Math.max(delta, 0) / length
      loss += Math.max(-delta, 0) / length
    } else {
      gain = (gain * (length - 1) + Math.max(delta, 0)) / length
      loss = (loss * (length - 1) + Math.max(-delta, 0)) / length
    }
  }
  return loss === 0 ? (gain === 0 ? 50 : 100) : 100 - 100 / (1 + gain / loss)
}

export function relativeVolume(candles: PriceCandle[]): number | null {
  if (candles.length < 21) return null
  const average = candles.slice(-21, -1).reduce((sum, c) => sum + c.volume, 0) / 20
  return average > 0 ? candles[candles.length - 1].volume / average : null
}

export function marketComparison(candles: PriceCandle[], spy: PriceCandle[]) {
  const market = new Map(spy.map(c => [c.timestamp.slice(0, 10), c.close]))
  const aligned = candles.filter(c => c.close > 0 && (market.get(c.timestamp.slice(0, 10)) ?? 0) > 0).slice(-61)
  if (aligned.length < 2) return null
  const first = aligned[0], last = aligned[aligned.length - 1]
  const equityReturn = (last.close / first.close - 1) * 100
  const spyReturn = ((market.get(last.timestamp.slice(0, 10)) as number) / (market.get(first.timestamp.slice(0, 10)) as number) - 1) * 100
  const x: number[] = [], y: number[] = []
  aligned.slice(1).forEach((c, i) => {
    x.push(c.close / aligned[i].close - 1)
    y.push((market.get(c.timestamp.slice(0, 10)) as number) / (market.get(aligned[i].timestamp.slice(0, 10)) as number) - 1)
  })
  const mx = x.reduce((s, v) => s + v, 0) / x.length, my = y.reduce((s, v) => s + v, 0) / y.length
  const covariance = x.reduce((s, v, i) => s + (v - mx) * (y[i] - my), 0)
  const denominator = Math.sqrt(x.reduce((s, v) => s + (v - mx) ** 2, 0) * y.reduce((s, v) => s + (v - my) ** 2, 0))
  return { equityReturn, spyReturn, correlation: denominator ? covariance / denominator : null,
    sessions: x.length, date: last.timestamp.slice(0, 10), start: first.timestamp.slice(0, 10) }
}

export function researchTime(value: string | null | undefined): string {
  if (!value) return 'Unavailable'
  const normalized = /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? 'Unavailable' : date.toLocaleString()
}

export function activityReason(reason: string): string {
  return ({ sweep_vol_oi: 'High volume / open interest', large_print: 'High session volume',
    pc_skew: 'Put/call volume skew', iv_spike: 'IV deviation' } as Record<string, string>)[reason] ?? reason.replaceAll('_', ' ')
}
