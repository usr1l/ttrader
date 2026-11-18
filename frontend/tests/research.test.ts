import assert from 'node:assert/strict'
import test from 'node:test'
import { marketComparison, relativeVolume, wilderRsi, activityReason } from '../src/lib/research.ts'
import { clampPanel, panelBounds } from '../src/lib/panelSizing.ts'

const candles = (closes: number[], volumes = closes.map(() => 100)) => closes.map((close, i) => ({
  timestamp: new Date(Date.UTC(2026, 0, i + 1)).toISOString(), open: close, high: close, low: close, close, volume: volumes[i],
}))

test('RSI handles insufficient data, flat prices, persistent gains and losses', () => {
  assert.equal(wilderRsi(candles([1, 2])), null)
  assert.equal(wilderRsi(candles(Array(20).fill(5))), 50)
  assert.equal(wilderRsi(candles(Array.from({ length: 20 }, (_, i) => i + 1))), 100)
  assert.equal(wilderRsi(candles(Array.from({ length: 20 }, (_, i) => 20 - i))), 0)
})

test('relative volume excludes the latest observation from its denominator', () => {
  const rows = candles(Array(21).fill(1), [...Array(20).fill(100), 1000])
  assert.equal(relativeVolume(rows), 10)
  assert.equal(relativeVolume(rows.slice(1)), null)
})

test('market comparison aligns dates and measures daily returns', () => {
  const rows = candles([10, 11, 10, 12])
  const comparison = marketComparison(rows, candles([100, 110, 100, 120]))
  assert.equal(comparison?.sessions, 3)
  assert.ok(Math.abs((comparison?.correlation ?? 0) - 1) < 1e-10)
  assert.ok(Math.abs((comparison?.equityReturn ?? 0) - 20) < 1e-10)
  assert.equal(marketComparison(rows, []), null)
})

test('volume ratios do not become claims about sweeps or individual prints', () => {
  assert.equal(activityReason('sweep_vol_oi'), 'High volume / open interest')
  assert.equal(activityReason('large_print'), 'High session volume')
})

test('panel sizes respect both panes and scale down coherently on small screens', () => {
  const bounds = panelBounds(1008, 360, 240)
  assert.deepEqual(bounds, [0.36, 0.76])
  assert.equal(clampPanel(0.9, bounds), 0.76)
  assert.equal(clampPanel(0.1, bounds), 0.36)
  assert.deepEqual(panelBounds(208, 180, 180), [0.5, 0.5])
})
