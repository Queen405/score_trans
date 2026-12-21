// Open the generated mark review platform in Chromium and verify real UI behavior.
const fs = require('fs')
const path = require('path')

function loadPlaywright() {
  const candidates = [
    path.join(__dirname, '../scripts/manual-shots/node_modules/playwright'),
    path.join(__dirname, '../desktop/node_modules/playwright'),
    'playwright',
  ]
  for (const candidate of candidates) {
    try { return require(candidate) } catch (_) { /* try the next local install */ }
  }
  throw new Error('Playwright is required for visual platform verification')
}

async function main() {
  const input = path.resolve(process.argv[2] || 'tmp/mark-review/index.html')
  const out = path.resolve(process.argv[3] || 'tmp/mark-review/chromium')
  fs.mkdirSync(out, { recursive: true })
  const { chromium } = loadPlaywright()
  let browser
  try { browser = await chromium.launch({ channel: 'msedge', headless: true }) }
  catch (_) { browser = await chromium.launch({ headless: true }) }
  const page = await browser.newPage({ viewport: { width: 1440, height: 1050 }, deviceScaleFactor: 1 })
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()) })
  await page.goto('file:///' + input.replace(/\\/g, '/'))
  await page.waitForTimeout(400)
  const counts = await page.evaluate(() => ({
    cards: document.querySelectorAll('.mark-card').length,
    svgs: document.querySelectorAll('.mark-card svg').length,
    structuralErrors: [...document.querySelectorAll('.mark-card')].filter(x => x.textContent.includes('结构异常')).length,
    real: document.querySelectorAll('.real-card').length,
    references: document.querySelectorAll('.ref-card').length,
    distinctRealReferences: new Set([...document.querySelectorAll('.real-card .compare > div:first-child img')].map(i => i.getAttribute('src')).filter(Boolean)).size,
    distinctRealTitles: new Set([...document.querySelectorAll('.real-card h3')].map(x => x.textContent.trim())).size,
    realOutputPages: document.querySelectorAll('.real-card .render-pages img').length,
    brokenSvg: [...document.querySelectorAll('.mark-card svg')].filter(s => /NaN|undefined/.test(s.outerHTML)).length,
  }))
  await page.screenshot({ path: path.join(out, 'marks-top.png'), fullPage: false })

  await page.selectOption('#instrument', 'guzheng')
  const guzhengVisible = await page.locator('.mark-card:visible').count()
  await page.locator('.mark-card:visible').first().scrollIntoViewIfNeeded()
  await page.screenshot({ path: path.join(out, 'marks-guzheng.png'), fullPage: false })
  await page.selectOption('#instrument', '')
  await page.fill('#search', 'grace')
  const graceVisible = await page.locator('.mark-card:visible').count()
  await page.fill('#search', '')
  await page.locator('#zoom').evaluate(el => { el.value = '2'; el.dispatchEvent(new Event('input', { bubbles: true })) })
  const zoom = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--zoom').trim())
  await page.locator('#zoom').evaluate(el => { el.value = '1'; el.dispatchEvent(new Event('input', { bubbles: true })) })

  await page.click('[data-tab="real"]')
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(out, 'real-scores.png'), fullPage: true })
  await page.click('[data-tab="references"]')
  await page.waitForTimeout(250)
  await page.screenshot({ path: path.join(out, 'references.png'), fullPage: false })

  const failedImages = await page.evaluate(() => [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src')))
  const report = { counts, guzhengVisible, graceVisible, zoom, errors, failedImages }
  fs.writeFileSync(path.join(out, 'report.json'), JSON.stringify(report, null, 2))
  console.log(JSON.stringify(report, null, 2))
  await browser.close()
  if (counts.cards < 68 || counts.svgs !== counts.cards || counts.structuralErrors || counts.real < 4 || counts.distinctRealReferences < 4 || counts.distinctRealTitles < 4 || counts.realOutputPages < 4 || counts.brokenSvg || guzhengVisible < 16 || graceVisible !== 2 || zoom !== '2' || errors.length || failedImages.length) process.exit(1)
}
main().catch(e => { console.error(e); process.exit(1) })
