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
  const history = page.getByRole('group', {name: 'Chart history'})
  const oldHistory = page.waitForResponse(r => r.url().includes('/GME/candles?') &&
    new URL(r.url()).searchParams.get('period') === 'max' && r.ok())
  await history.getByText(/Loaded /).waitFor()
  await chart.press('Home')
  const full = await (await oldHistory).json()
  assert.ok(full.candles.length > 400)
  const earliest = full.candles[0].timestamp.slice(0, 10)
  await history.getByText(new RegExp(earliest)).waitFor()
  await button('All history', history).click()
  await chart.press('Home')
  await page.getByRole('region', {name: 'Selected bar'}).getByText(new RegExp(earliest)).first().waitFor()
  await button('Recent bars', history).click()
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

test('collect, import, review, pin and export a research investigation', {timeout: 180000}, async t => {
  const directory = await mkdtemp(path.join(tmpdir(), 'ttrader-investigation-'))
  await writeFile(path.join(directory, 'feed'), 'workflow')
  const api = await start(directory)
  t.after(async () => { await api.stop(); await rm(directory, {recursive: true, force: true}) })
  const browser = await chromium.launch({executablePath: process.env.CHROME_BIN || undefined})
  t.after(() => browser.close())
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}})
  page.setDefaultTimeout(15000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const button = name => page.getByRole('button', {name, exact: true})
  // A wrapping label on a select can include its option text in the accessible name.
  const workspacePanel = page.getByRole('region', {name: 'Timeline', exact: true})
  const field = name => workspacePanel.getByLabel(new RegExp('^' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))
  const panel = name => field('Research history panel').selectOption(name)

  async function act(method, suffix, action) {
    const response = page.waitForResponse(r => {
      const pathname = new URL(r.url()).pathname
      return r.request().method() === method && (suffix instanceof RegExp ? suffix.test(pathname) : pathname.endsWith(suffix))
    })
    await action()
    const result = await response
    assert.ok(result.ok(), `${result.status()} ${await result.text()}`)
    return result.json()
  }
  async function download(link) {
    const event = page.waitForEvent('download')
    await link.click()
    return readFile(await (await event).path(), 'utf8')
  }
  const first = page.waitForResponse(r => r.ok() && r.url().includes('/GME/candles'))
  await page.goto(api.url)
  const bars = (await (await first).json()).candles
  const eventDay = bars.find(b => b.close === 120).timestamp.slice(0, 10)
  const startDay = bars[21].timestamp.slice(0,10)
  const endDay = bars[24].timestamp.slice(0,10)
  await button('Track security').click()
  await button('Pause tracking').waitFor()

  await page.getByRole('button', {name:/Search ticker/}).click()
  const search = page.getByPlaceholder(/search/i)
  await search.fill('SPY')
  await act('GET', '/SPY/candles', () => search.press('Enter'))
  await button('GME').click()
  await page.getByRole('heading', {name:'GME',exact:true}).waitFor()
  await button('Expand panel').click()
  const coverage = await act('GET','/GME/coverage', () => panel('Collection'))
  assert.ok(coverage.datasets.some(d => d.dataset === 'daily_prices'), JSON.stringify(coverage))
  await field('Dataset').selectOption('daily_prices')
  await act('POST', '/collection/refresh', () => button('Queue refresh').click())
  await field('Status').selectOption('queued')
  const paused = await act('POST','/pause', () => button('Pause').first().click())
  await field('Status').selectOption('paused')
  await act('POST','/resume', () => button('Resume').first().click())
  assert.ok(paused)

  const csv = size => `id,date,ticker,size\nf1,${eventDay},GME,1677000\nf2,${eventDay},GME,${size}\n`
  async function importTape(bytes, expectedAction) {
    await panel('Import evidence')
    await field('Evidence file').setInputFiles({name:'fixture.csv',mimeType:'text/csv',buffer:Buffer.from(bytes)})
    await field('Source name').fill('Fixture tape')
    await field('Source URL').fill('https://example.org/fixture-tape')
    await field('Unit').fill('shares')
    await field('Venue').fill('TEST')
    await field('Condition').fill('7')
    await page.getByRole('checkbox', {name:/contains every matching observation/}).check()
    await field('Coverage start').fill(startDay)
    await field('Coverage end').fill(endDay)
    const preview = await act('POST','/imports/preview', () => button('Preview import').click())
    assert.equal(preview.error_count, 0)
    assert.ok(preview.preview.some(row => row.action === expectedAction))
    await act('POST','/imports/confirm', () => button('Confirm import').click())
    await page.getByText(/Import confirmed/).waitFor()
  }
  await importTape(csv(1677000), 'add')
  await panel('Evidence')
  const records = field('Dataset filter')
  await records.fill('print')
  const firstRecord = page.locator('details').filter({has: page.locator('summary').filter({hasText: /print/})}).first()
  await firstRecord.locator('summary').click()
  const originalLink = firstRecord.getByRole('link',{name:'Download original'})
  const originalUrl = await originalLink.getAttribute('href')
  const version = originalUrl.match(/version\/(\d+)/)[1]
  assert.equal(await download(originalLink), csv(1677000))

  await panel('Inbox')
  await page.getByText(/Detection rules · v1/).click()
  await field('Daily move (%)').fill('6')
  await act('PUT','/review/rules', () => button('Save rule version').click())
  await act('POST','/review/rescan', () => button('Rescan captured history').click())
  await field('Capture').selectOption('historical')
  const episode = workspacePanel.locator('summary').filter({hasText:new RegExp('^'+eventDay+' · GME · .*triggers · pending$')})
  await episode.click()
  const openEpisode = episode.locator('xpath=..')
  await openEpisode.locator('summary').filter({hasText:/daily_move.*rule v2$/}).click()
  const inputLink = openEpisode.getByRole('link', {name:/^#\d+$/}).first()
  const input = await page.request.get(new URL(await inputLink.getAttribute('href'),api.url).href)
  assert.equal((await input.json()).ticker,'GME')
  await openEpisode.getByLabel('Review annotation').fill('Check the fixture tape and opposing evidence.')
  const accepted = await act('PATCH', /\/review\/candidates\/\d+$/, () => button('Accept into journal').click())
  assert.ok(accepted.entry_id)

  await panel('Investigations')
  await button('New investigation').click()
  await field('Question').fill('How often did the documented prints accompany the move?')
  await field('Event type').selectOption('source_observation')
  await field('Event definition').fill('Fixture TEST prints of exactly 1,677,000 shares')
  await field('Source name').fill('Fixture tape')
  await field('Venue').fill('TEST')
  await field('Condition').fill('7')
  await field('Match values (JSON)').fill('{"size":1677000}')
  await field('Start date').fill(startDay)
  await field('End date').fill(endDay)
  await field('Outcome horizon (sessions)').fill('1')
  await page.getByText('Evidence and exclusions',{exact:true}).click()
  await field('Journal entry IDs and stances').fill(`${accepted.entry_id} supports`)
  await field('Source version IDs and stances').fill(`${version} context`)
  const inv = await act('POST','/investigations', () => button('Create and pin comparison').click())
  const originalPinId = inv.pins[0].id
  const jsonLink = page.getByRole('link',{name:'Export JSON'})
  const csvLink = page.getByRole('link',{name:'Export CSV'})
  const original = JSON.parse(await download(jsonLink))
  assert.equal(original.summary.documented_examples, 2)
  assert.equal(original.summary.documented_days, 1)
  assert.equal(original.summary.denominator, 4)
  assert.equal(original.summary.controls, 1)
  assert.ok(original.source_evidence.some(ref => String(ref.version_id)===version))
  const exportedCsv = await download(csvLink)
  assert.match(exportedCsv, /benchmark_return_pct/)
  assert.match(exportedCsv, /source_versions/)

  await importTape(csv(500), 'revise')
  await panel('Evidence')
  await field('Dataset filter').fill('print')
  await page.getByRole('checkbox', {name:/revision/i}).check()
  const revisions = page.locator('details').filter({has:page.locator('summary').filter({hasText:/print/})})
  const corrected = revisions.filter({has:page.locator('summary').filter({hasText:/v2|revision 2|r2/i})}).first()
  await corrected.locator('summary').click()
  assert.equal(await download(corrected.getByRole('link',{name:'Download original'})), csv(500))
  assert.equal(await page.request.get(new URL(originalUrl,api.url).href).then(r=>r.text()), csv(1677000))

  await panel('Investigations')
  await field('Investigation').selectOption(String(inv.id))
  const latest = await act('POST',`/investigations/${inv.id}/pins`, () => button('Pin another comparison').click())
  assert.equal(latest.summary.documented_examples, 1)
  await field('Saved comparison').selectOption(String(originalPinId))
  await workspacePanel.locator(`a[href*='/pins/${originalPinId}/export?format=json']`).waitFor()
  assert.deepEqual(JSON.parse(await download(jsonLink)), original)
  assert.equal(await download(csvLink), exportedCsv)

  await panel('Weekly digest')
  await page.getByText(/1 accepted/).waitFor()
  await button(`Entry #${accepted.entry_id}`).click()
  await page.getByText('Check the fixture tape and opposing evidence.',{exact:true}).first().waitFor()
  await page.setViewportSize({width:390,height:844})
  await button('Timeline').click()
  await panel('Weekly digest')
  await button(`Investigation #${inv.id}`).click()
  await workspacePanel.getByRole('heading',{name:inv.definition.question}).waitFor()
  await workspacePanel.getByText('Pinned definition and evidence',{exact:true}).click()
  await workspacePanel.getByRole('link',{name:`Version #${version}`,exact:true}).waitFor()
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  assert.deepEqual(errors, [])
})
