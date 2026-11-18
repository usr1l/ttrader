import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createServer } from 'vite'

test('public market panels keep latest and cutoff data, controls, and requests distinct', async t => {
  const server = await createServer({ server: { middlewareMode: true, watch: null, hmr: false } })
  t.after(() => server.close())
  const { FailsPanel } = await server.ssrLoadModule('/src/components/research/FailsPanel.tsx')
  const { ShortActivityPanel } = await server.ssrLoadModule('/src/components/research/ShortActivityPanel.tsx')
  const { researchApi } = await server.ssrLoadModule('/src/lib/researchApi.ts')
  const { http } = await server.ssrLoadModule('/src/lib/api.ts')
  const client = new QueryClient()
  t.after(() => client.clear())
  const ticker = 'BRK.B'
  const cutoff = '2026-11-01T07:00:00-05:00'
  const props = { ticker, publicBy: cutoff }
  const common = { ticker, sources: [], notes: [] }
  const balance = { change: null, reference_price: null, settlement_date: '2026-10-01', cusip: '012345678' }
  const fails = { ...common, cusips: [balance.cusip], selected_cusip: balance.cusip }
  const short = { ...common, short_volume: [], short_interest: [] }
  client.setQueryData(['research', ticker, 'fails', undefined, cutoff], { ...fails, records: [
    { ...balance, quantity: 9, percentile: null, baseline_count: 0 },
  ] })
  client.setQueryData(['research', ticker, 'fails', undefined, null], { ...fails, records: [
    { ...balance, quantity: 11, percentile: 100, baseline_count: 1 },
  ] })
  client.setQueryData(['research', ticker, 'short', cutoff], short)
  client.setQueryData(['research', ticker, 'short', null], short)
  function render(component, componentProps) {
    return renderToStaticMarkup(createElement(QueryClientProvider, { client }, createElement(component, componentProps)))
  }
  const pastFails = render(FailsPanel, props)
  assert.match(pastFails, /Needs one prior observation/)
  assert.match(pastFails, /Percentile among prior observations/)
  assert.doesNotMatch(pastFails, /Refresh SEC|Import SEC ZIP|Analyze vs SPY/)
  const currentFails = render(FailsPanel, { ticker })
  for (const label of ['Retrospective percentile', 'Refresh SEC', 'Import SEC ZIP', 'Analyze vs SPY']) {
    assert.ok(currentFails.includes(label), label)
  }
  const pastShort = render(ShortActivityPanel, props)
  assert.match(pastShort, /was available by this cutoff/)
  assert.doesNotMatch(pastShort, /Refresh FINRA/)
  assert.match(render(ShortActivityPanel, { ticker }), /Refresh FINRA/)

  const requests = []
  http.defaults.adapter = async config => {
    requests.push(new URL(http.getUri(config), 'http://fixture.local'))
    return { data: {}, status: 200, statusText: 'OK', config, headers: {} }
  }
  await researchApi.shortActivity(ticker, cutoff)
  await researchApi.fails(ticker, balance.cusip, cutoff)
  await researchApi.fails(ticker)
  assert.deepEqual(requests.map(url => url.searchParams.get('public_by')), [cutoff, cutoff, null])
  assert.equal(requests[1].searchParams.get('cusip'), balance.cusip)
})
