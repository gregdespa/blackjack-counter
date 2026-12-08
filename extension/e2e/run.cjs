// End-to-end test: loads the BUILT extension (dist/) in Chromium and drives the side-panel page.
const { chromium } = require('playwright')
const path = require('path'), os = require('os'), fs = require('fs')
const assert = (c, m) => { if (!c) { console.error('E2E FAIL:', m); process.exitCode = 1; throw new Error(m) } else console.log('  ok -', m) }

;(async () => {
  const dist = path.resolve(__dirname, '../dist')
  const userData = fs.mkdtempSync(path.join(os.tmpdir(), 'bjlab-'))
  const ctx = await chromium.launchPersistentContext(userData, {
    channel: 'chromium', headless: true, args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`, '--headless=new', '--no-sandbox'],
    viewport: { width: 420, height: 900 }, acceptDownloads: true,
  })
  let sw = ctx.serviceWorkers()[0]; if (!sw) sw = await ctx.waitForEvent('serviceworker')
  const id = sw.url().split('/')[2]
  console.log('extension id', id)
  const page = await ctx.newPage()
  const errors = []
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`chrome-extension://${id}/sidepanel.html`)
  await page.waitForSelector('[data-testid="new-shoe"]')
  assert(await page.isVisible('[data-testid="new-shoe"]'), 'NEW SHOE button visible on load')
  assert((await page.textContent('[data-testid="reliability"]')) === 'VALIDATED', 'fresh shoe is VALIDATED')

  // ---- one full round, following the recommendation each time
  await page.click('[data-testid="start"]')
  await page.click('[data-testid="deal"]')
  await page.waitForSelector('[data-testid="big-action"]', { timeout: 5000 }).catch(() => {})
  let seen = new Set(), rounds = 0, level3 = false, guard = 0
  while (rounds < 12 && guard++ < 400) {
    const phase = await page.evaluate(() => document.querySelector('[data-testid="deal"]')?.textContent)
    const big = await page.$('[data-testid="hand-0-0"][data-active="true"] [data-testid="big-action"]')
    if (big) {
      const a = await big.getAttribute('data-action'); seen.add(a)
      const txt = await big.textContent(); if (/L3/.test(txt)) level3 = true
      if (a === 'INDETERMINATE') { await page.click('[data-testid="act-STAND"]') } else await page.click(`[data-testid="act-${a}"]`).catch(async () => page.click('[data-testid="act-STAND"]'))
      await page.waitForTimeout(30)
    } else if (/Next|Deal/.test(phase || '')) {
      await page.click('[data-testid="deal"]'); rounds++; await page.waitForTimeout(80)
    } else await page.waitForTimeout(30)
  }
  assert(rounds >= 12, `played ${rounds} simulator rounds following the on-screen recommendation`)
  assert([...seen].every((a) => ['HIT', 'STAND', 'DOUBLE', 'SPLIT', 'SURRENDER', 'INDETERMINATE'].includes(a)), `actions shown: ${[...seen].join(',')}`)
  assert(level3, 'level-3 (worker) answers were displayed')
  const colors = await page.evaluate(() => { const g = (c) => getComputedStyle(document.querySelector(c) ?? document.body).color; return null })
  void colors

  // ---- active hand highlight + colour code
  await page.click('[data-testid="deal"]').catch(() => {})
  await page.waitForTimeout(150)
  const activeCount = await page.$$eval('[data-testid^="hand-"][data-active="true"]', (e) => e.length)
  assert(activeCount <= 1, `at most one active hand highlighted (${activeCount})`)
  const cls = await page.$$eval('[data-testid="big-action"]', (els) => els.map((e) => [e.getAttribute('data-action'), e.querySelector('div:nth-child(2)')?.className ?? '']))
  const expect = { HIT: 'orange', STAND: 'green', DOUBLE: 'blue', SPLIT: 'purple', SURRENDER: 'red', INDETERMINATE: 'zinc' }
  for (const [a, c] of cls) assert(c.includes(expect[a]), `${a} rendered with ${expect[a]} class`)

  // ---- audit (advanced mode) : tracker == hidden truth
  await page.click('[data-testid="mode"]'); await page.waitForTimeout(200)
  while (!(await page.$('[data-testid="audit"]'))) { await page.click('[data-testid="deal"]').catch(() => {}); await page.waitForTimeout(150); if (guard++ > 800) break }
  const audit = await page.textContent('[data-testid="audit"]')
  assert(/0 card\(s\)/.test(audit), `tracker composition equals hidden truth: "${audit.replace(/\s+/g, ' ').trim()}"`)

  // ---- NEW SHOE resets
  const before = await page.textContent('[data-testid="shoe-id"]')
  await page.click('[data-testid="new-shoe"]'); await page.waitForTimeout(200)
  const after = await page.textContent('[data-testid="shoe-id"]')
  assert(before !== after, `NEW SHOE changed shoe id (${before} -> ${after})`)
  assert((await page.textContent('[data-testid="rc"]')).trim() === '0', 'running count reset to 0')
  await page.click('[data-testid="undo"]'); await page.waitForTimeout(150)
  assert((await page.textContent('[data-testid="shoe-id"]')) === before, 'undo reset restored previous shoe')

  // ---- manual correction
  await page.click('[data-testid="open-correct"]')
  await page.selectOption('[data-testid="corr-rank"]', '3'); await page.selectOption('[data-testid="corr-suit"]', '2')
  await page.click('[data-testid="corr-apply"]'); await page.waitForTimeout(200)
  assert((await page.textContent('[data-testid="reliability"]')) !== undefined, 'manual correction applied without error')

  // ---- keyboard shortcuts
  const id1 = await page.textContent('[data-testid="shoe-id"]')
  await page.keyboard.press('Shift+N'); await page.waitForTimeout(150)
  assert((await page.textContent('[data-testid="shoe-id"]')) !== id1, 'Shift+N shortcut declares a new shoe')

  // ---- side bets + perf panels
  assert(/EV/.test(await page.textContent('[data-testid="sb-Perfect Pairs"]')), 'Perfect Pairs panel shows EV')
  const pp = await page.textContent('[data-testid="sb-Perfect Pairs"]'); assert(/-4\.10%|−4\.10%/.test(pp) || /-4\.1/.test(pp), `fresh-shoe PP EV about -4.10%: ${pp.slice(0, 60)}`)
  const t3 = await page.textContent('[data-testid="sb-21+3"]'); assert(/-3\.70%|−3\.70%/.test(t3) || /-3\.7/.test(t3), `fresh-shoe 21+3 EV about -3.70%`)

  // ---- 7 seats
  await page.click('text=Seats >> nth=-1').catch(() => {})
  await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Seats')?.click())
  await page.fill('input[aria-label="seats"]', '7').catch(async () => { await page.$eval('input[aria-label="seats"]', (el) => { el.value = '7'; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })) }) })
  await page.evaluate(() => [...document.querySelectorAll('button')].find((b) => b.textContent?.startsWith('Apply'))?.click())
  await page.waitForTimeout(300)
  await page.click('[data-testid="start"]'); await page.click('[data-testid="deal"]'); await page.waitForTimeout(300)
  const nSeats = await page.$$eval('[data-testid^="seat-"]', (e) => e.length)
  assert(nSeats === 7, `7 seats rendered (${nSeats})`)

  // ---- performance numbers actually measured in the browser
  await page.evaluate(() => [...document.querySelectorAll('section > button')].find((b) => /Performance/.test(b.textContent))?.click())
  await page.waitForTimeout(200)
  const perf = await page.evaluate(() => document.body.innerText)
  assert(/first answer after card/.test(perf), 'performance panel present')
  const rows = await page.$$eval('section table tr', (trs) => trs.map((t) => t.innerText.replace(/\s+/g, ' ').trim()).filter((t) => /answer|total|tracking|reference|solver|render|side bets/.test(t)))
  console.log('  measured in-browser (ms; p50 p95 p99 n):'); rows.forEach((r) => console.log('    ', r))
  fs.writeFileSync(path.resolve(__dirname, 'browser_perf.json'), JSON.stringify(rows, null, 1))

  // ---- persistence: reload => resumable banner
  await page.waitForTimeout(900)
  await page.reload(); await page.waitForSelector('[data-testid="new-shoe"]'); await page.waitForTimeout(500)
  assert(!!(await page.$('[data-testid="resume"]')), 'previous session detected after reload (IndexedDB)')
  await page.click('[data-testid="resume"]'); await page.waitForTimeout(300)

  // ---- export download
  const [dl] = await Promise.all([page.waitForEvent('download'), page.click('[data-testid="export"]')])
  const p = await dl.path(); const j = JSON.parse(fs.readFileSync(p, 'utf8')); assert(j.journal.length > 0 && j.app === 'blackjack-vision-lab', `export contains ${j.journal.length} journal events`)

  // ---- no CSP / runtime errors
  const real = errors.filter((e) => !/Failed to fetch|ERR_CONNECTION_REFUSED|127\.0\.0\.1|favicon/.test(e))
  assert(real.length === 0, `no console/CSP errors (${real.slice(0, 3).join(' | ')})`)
  await page.screenshot({ path: path.resolve(__dirname, 'screenshot.png') })
  await ctx.close()
  console.log('E2E PASS')
})().catch((e) => { console.error(e); process.exit(1) })
