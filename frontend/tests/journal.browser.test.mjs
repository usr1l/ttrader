import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import { chromium } from 'playwright'

const backend = fileURLToPath(new URL('../../backend/', import.meta.url))
const python = process.env.TTRADER_TEST_PYTHON || path.join(backend, '.venv/bin/python')

async function start(directory, port = 0) {
  const server = spawn(python, ['-m', 'tests.journal_browser_server', directory, String(port)],
    {cwd: directory, stdio: ['ignore', 'pipe', 'pipe'], env: {...process.env, PYTHONPATH: backend,
      DATABASE_URL: `sqlite:///${path.join(directory, 'journal.db')}`, HISTORY_DATA_DIR: path.join(directory, 'archive'),
      SENTIMENT_WARMUP_ENABLED: 'false'}})
  let output = ''
  const exit = once(server, 'exit')
  try {
    const url = await new Promise((resolve, reject) => {
      const timed = setTimeout(() => reject(new Error(`Server failed to start: ${output}`)), 45000)
      function observe(chunk) {
        output = (output + chunk.toString()).slice(-5000)
        const match = output.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
        if (match) { clearTimeout(timed); resolve(match[1]) }
      }
      server.stdout.on('data', observe)
      server.stderr.on('data', observe)
      exit.then(() => { clearTimeout(timed); reject(new Error(output)) }, reject)
    })
    return {url, stop: async () => { server.kill(); await exit }}
  } catch (error) {
    server.kill()
    throw error
  }
}

test('chart selection, attachment, ticker switch, restart and source correction', {timeout: 140000}, async t => {
  const directory = await mkdtemp(path.join(tmpdir(), 'ttrader-journal-'))
  const feed = path.join(directory, 'feed')
  await writeFile(feed, 'original')
  let api = await start(directory)
  t.after(async () => { await api.stop(); await rm(directory, {recursive: true, force: true}) })
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN || undefined})
  t.after(() => browser.close())
  const page = await browser.newPage({viewport: {width: 1440, height: 960}})
  page.setDefaultTimeout(8000)
  const errors = []
  const requests = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', request => requests.push(new URL(request.url()).pathname))
  const button = (name, root = page) => root.getByRole('button', {name, exact: true})
  const chart = page.getByRole('group', {name: /Price chart/})
  const timeline = page.getByRole('region', {name: 'Timeline'})
  const details = page.getByRole('complementary', {name: 'Details'})

  async function choose(ticker) {
    await page.getByRole('button', {name: /Search ticker/}).click()
    const input = page.getByPlaceholder(/search/i)
    await input.fill(ticker)
    await input.press('Enter')
    await page.getByRole('heading', {name: ticker, exact: true}).waitFor()
  }
  async function selectLast() {
    await chart.press('End')
    await page.getByRole('region', {name: 'Selected bar'}).waitFor()
  }

  await page.clock.install()
  await Promise.all([page.waitForResponse(r => r.url().includes('/GME/candles') && r.ok()), page.goto(api.url)])
  await button('Track security').click()
  await button('Pause tracking').waitFor()
  await page.getByLabel('RSI (14)', {exact: true}).check()
  await page.getByLabel('MACD (12,26,9)', {exact: true}).check()
  await chart.click({position: {x: 180, y: 55}})
  const clicked = page.getByRole('region', {name: 'Selected bar'})
  await clicked.waitFor()
  const clickedEvidence = await clicked.innerText()
  const area = button('Area')
  await area.click()
  assert.equal(await clicked.innerText(), clickedEvidence)
  const readout = page.getByRole('group', {name: 'Chart OHLCV'})
  await chart.hover({position: {x: 190, y: 52}})
  const areaReadout = await readout.innerText()
  assert.match(areaReadout, /10,\d{3}/)
  await button('Candles').click()
  await chart.hover({position: {x: 190, y: 52}})
  assert.equal(await readout.innerText(), areaReadout)
  await selectLast()
  const selected = page.getByRole('region', {name: 'Selected bar'})
  const evidence = await selected.innerText()
  assert.match(evidence, /10,154/)
  await button('Area').click()
  assert.equal(await selected.innerText(), evidence)
  await chart.press('ArrowLeft')
  assert.match(await selected.innerText(), /10,153/)
  await chart.press('End')
  await button('Add observation').click()
  await page.getByLabel('Note', {exact: true}).fill('Fixture closing volume')
  await page.getByLabel('Attachments').setInputFiles({name: 'evidence.txt', mimeType: 'text/plain', buffer: Buffer.from('source bytes')})
  const posted = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/journal'))
  await button('Save observation').click()
  const response = await posted
  assert.equal(response.status(), 201, await response.text())
  const saved = await response.json()
  assert.equal(saved.view.mode, 'area')
  assert.deepEqual(saved.view.indicators, ['rsi', 'macd'])
  assert.ok(saved.view.from && saved.view.to && saved.view.from < saved.view.to)
  assert.equal(saved.saved_bar.volume, 10154)
  const file = page.getByRole('link', {name: 'evidence.txt'})
  const download = page.waitForEvent('download')
  await file.click()
  assert.equal(await readFile(await (await download).path(), 'utf8'), 'source bytes')

  for (const symbol of ['AAPL', 'BRK.B', 'SPY']) {
    await choose(symbol)
    await button('Track security').click().catch(async error => {
      throw new Error(`${symbol}: ${await page.locator('body').innerText()}; ${errors.join(', ')}`, {cause: error})
    })
    await button('Pause tracking').waitFor()
  }
  await button('Add dated event').click()
  await page.getByLabel('Event date', {exact: true}).fill('2024-05-01')
  await page.getByLabel('Note', {exact: true}).fill('Date-only fixture')
  await page.getByLabel('Scope').selectOption('market')
  await button('Save observation').click()
  await timeline.getByText('Date-only fixture', {exact: true}).waitFor()
  await button('Add dated event').click()
  await page.getByLabel('Event precision').selectOption('time')
  await page.getByLabel('Event timestamp').fill('2024-05-01T16:30:00-04:00')
  await page.getByLabel('Note', {exact: true}).fill('After-hours fixture')
  await button('Save observation').click()
  await timeline.getByText('After-hours fixture', {exact: true}).waitFor()

  await api.stop()
  await writeFile(feed, 'corrected')
  api = await start(directory, new URL(api.url).port)
  await page.reload()
  await page.getByRole('heading', {name: 'SPY', exact: true}).waitFor()
  await button('GME').click()
  await timeline.getByText('Date-only fixture').waitFor()
  await timeline.getByText('Fixture closing volume').click()
  const original = details.getByRole('region', {name: 'As saved'})
  const corrected = details.getByRole('region', {name: 'Latest correction'})
  await corrected.waitFor()
  assert.match(await original.innerText(), /10,154/)
  assert.match(await corrected.innerText(), /20,154/)
  assert.equal(await button('Area').getAttribute('aria-pressed'), 'true')

  await page.setViewportSize({width: 390, height: 844})
  await button('Chart').click()
  await chart.waitFor()
  const poll = page.waitForResponse(r => r.url().includes('/GME/candles') && r.ok())
  await page.clock.fastForward(61000)
  await poll
  await button('Details').click()
  assert.match(await original.innerText(), /10,154/)
  assert.match(await corrected.innerText(), /20,154/)
  await button('Timeline').click()
  await timeline.getByText('Fixture closing volume').click()
  await original.waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  // A failed provider refresh still replays previously saved values and bytes.
  await writeFile(feed, 'offline')
  await Promise.all([page.waitForResponse(r => r.url().includes('/GME/candles') && r.ok()), page.reload()])
  await button('Timeline').click()
  await timeline.getByText('Fixture closing volume').click()
  assert.match(await original.innerText(), /10,154/)
  assert.equal((await page.request.get(new URL(await file.getAttribute('href'), api.url).href)).status(), 200)
  assert.equal(requests.some(p => /forecast|training|signals/.test(p)), false)
  assert.deepEqual(errors, [])
})
