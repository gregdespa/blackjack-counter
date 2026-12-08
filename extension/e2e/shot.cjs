const { chromium } = require('playwright'); const path=require('path'),os=require('os'),fs=require('fs')
;(async()=>{
  const dist=path.resolve(__dirname,'../dist'); const ud=fs.mkdtempSync(path.join(os.tmpdir(),'bjs-'))
  const ctx=await chromium.launchPersistentContext(ud,{channel:'chromium',headless:true,args:[`--disable-extensions-except=${dist}`,`--load-extension=${dist}`,'--headless=new','--no-sandbox'],viewport:{width:420,height:980},deviceScaleFactor:2})
  let sw=ctx.serviceWorkers()[0]||await ctx.waitForEvent('serviceworker'); const id=sw.url().split('/')[2]
  const page=await ctx.newPage(); await page.goto(`chrome-extension://${id}/sidepanel.html?debug`); await page.waitForSelector('[data-testid="new-shoe"]')
  await page.click('[data-testid="start"]')
  // find a round that starts with a user decision
  for (let i=0;i<30;i++){ await page.click('[data-testid="deal"]'); await page.waitForTimeout(250); if (await page.$('[data-testid="hand-0-0"][data-active="true"] [data-testid="big-action"][data-action="DOUBLE"], [data-testid="hand-0-0"][data-active="true"] [data-testid="big-action"][data-action="SPLIT"]')) break; await page.evaluate(()=>{const l=window.__lab; let g=0; while(l.getState().phase==='PLAYER'&&g++<30){const st=l.getState();const s=st.seats[st.activeSeat??-1];const d=s?.decisions[s.activeHand]; l.act(d?d.action:'STAND')} l.nextRound()}) }
  await page.evaluate(()=>{document.querySelector('main').scrollTop=0}); await page.waitForTimeout(400)
  await page.screenshot({path:path.resolve(__dirname,'../../docs/ui_screenshot.png')})
  await ctx.close()
})()
