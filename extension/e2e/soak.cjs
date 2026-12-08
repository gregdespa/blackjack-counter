// Browser soak: drives the REAL built extension through thousands of rounds (following the on-screen action),
// forcing GC and sampling the JS heap. Duration via SOAK_SECONDS (default 240).
const { chromium } = require('playwright'); const path = require('path'), os = require('os'), fs = require('fs')
;(async () => {
  const dist = path.resolve(__dirname, '../dist'), ud = fs.mkdtempSync(path.join(os.tmpdir(), 'bjsoak-'))
  const ctx = await chromium.launchPersistentContext(ud, { channel: 'chromium', headless: true, args: [`--disable-extensions-except=${dist}`, `--load-extension=${dist}`, '--headless=new', '--no-sandbox', '--js-flags=--expose-gc'] })
  let sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker'); const id = sw.url().split('/')[2]
  const page = await ctx.newPage(); const errors = []; page.on('pageerror', (e) => errors.push(String(e)))
  await page.goto(`chrome-extension://${id}/sidepanel.html?debug`); await page.waitForSelector('[data-testid="new-shoe"]')
  const secs = Number(process.env.SOAK_SECONDS || 240); const samples = []
  const r = await page.evaluate(async (secs) => {
    const lab = window.__lab; lab.start(); const t0 = performance.now(); let rounds = 0; const samples = []
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
    const heap = async () => { window.gc && window.gc(); await sleep(50); window.gc && window.gc(); return performance.memory.usedJSHeapSize / 1048576 }
    const base = await heap(); let next = 30
    while ((performance.now() - t0) / 1000 < secs) {
      lab.deal(); let guard = 0
      while (lab.getState().phase === 'PLAYER' && guard++ < 40) {
        const st = lab.getState(); const seat = st.seats[st.activeSeat ?? -1]; const hi = seat?.activeHand; const d = hi != null ? seat.decisions[hi] : null
        await sleep(0); lab.act(d && d.action !== 'INDETERMINATE' ? d.action : 'STAND')
      }
      lab.nextRound(); rounds++
      if ((performance.now() - t0) / 1000 >= next) { samples.push({ t: Math.round((performance.now() - t0) / 1000), rounds, heap_mb: await heap(), journal: lab.getState().snap.observed }); next += 30 }
      if (rounds % 50 === 0) await sleep(0)
    }
    const s = lab.getState()
    return { base, rounds, samples, final: await heap(), perf: s.perf, log: s.log.length }
  }, secs)
  fs.writeFileSync(path.resolve(__dirname, 'browser_soak.json'), JSON.stringify({ ...r, errors }, null, 1))
  console.log(JSON.stringify({ rounds: r.rounds, base_mb: r.base, final_mb: r.final, samples: r.samples.map((s) => `${s.t}s:${s.heap_mb.toFixed(1)}MB`), pageerrors: errors.length, logLen: r.log, total_p95: r.perf.total.p95, first_p95: r.perf.firstAnswer.p95 }, null, 1))
  await ctx.close()
})().catch((e) => { console.error(e); process.exit(1) })
