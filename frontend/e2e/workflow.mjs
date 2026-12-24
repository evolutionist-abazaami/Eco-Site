// End-to-end check of the main workflow in a real browser (Microsoft Edge).
// Needs the API on :8000 and the app on :5173.  Usage: node e2e/workflow.mjs [screenshot folder]
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright-core'

const out = process.argv[2] ?? 'e2e/output', APP = process.env.APP_URL ?? 'http://localhost:5173'
mkdirSync(out, { recursive: true })
const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL ?? 'msedge' })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true })
page.setDefaultTimeout(10_000)
const problems = []
page.on('pageerror', (e) => problems.push(`page error: ${e.message}`))
page.on('console', (m) => m.type() === 'error' && !/tile\.open/.test(m.location().url) && problems.push(`console: ${m.text()} ${m.location().url}`))
const step = async (name, fn) => {
  const t = Date.now()
  try { await fn(); console.log(`ok    ${name} (${Date.now() - t} ms)`) } catch (e) { await page.screenshot({ path: `${out}/failure.png` }); console.log(`FAIL  ${name}: ${e.message.split('\n').slice(0, 6).join(' | ')}`); console.log(problems.join('\n')); await browser.close(); process.exit(1) }
}
const shot = (n, fullPage = false) => page.screenshot({ path: `${out}/${n}.png`, fullPage })
const settle = async () => { await page.waitForLoadState('networkidle', { timeout: 6000 }).catch(() => {}); await page.waitForTimeout(300) }
/** The map must have a real size and draw more than one flat colour. */
const mapDrawn = async () => {
  const canvas = page.locator('canvas.maplibregl-canvas').first(); await canvas.waitFor()
  const colours = await canvas.evaluate((c) => { const k = Object.assign(document.createElement('canvas'), { width: 60, height: 60 }), g = k.getContext('2d'); g.drawImage(c, 0, 0, 60, 60); const d = g.getImageData(0, 0, 60, 60).data, seen = new Set(); for (let i = 0; i < d.length; i += 4) seen.add(`${d[i] >> 4},${d[i + 1] >> 4},${d[i + 2] >> 4}`); return c.clientHeight > 200 ? seen.size : 0 })
  if (colours < 3) throw new Error(`the map looks blank (${colours} colours)`)
}
const nav = async (label) => { await page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: label, exact: true }).click(); await settle() }

await step('landing page', async () => { await page.goto(APP); await page.getByRole('heading', { level: 1 }).waitFor(); await settle(); await page.getByRole('button', { name: 'Sunyani Municipal' }).click(); await page.getByRole('img', { name: /^Suitability map of Sunyani Municipal/ }).waitFor(); await settle(); await shot('01-landing', true) })
await step('protected page redirects to sign-in', async () => { await page.goto(`${APP}/app/map`); await page.waitForURL('**/login') })
await step('register', async () => {
  await page.goto(`${APP}/register`)
  await page.getByLabel('Full name').fill('Ama Mensah'); await page.getByLabel('Email').fill(`e2e-${Date.now()}@example.com`); await page.getByLabel('Password').fill('correct horse battery')
  await shot('02-register'); await page.getByRole('button', { name: 'Create account' }).click(); await page.waitForURL('**/dashboard')
})
await step('create a workspace and choose a district', async () => {
  await nav('Workspaces'); await page.getByRole('button', { name: 'New workspace' }).click()
  await page.getByLabel('Name', { exact: true }).fill('E2E workspace'); await page.getByRole('button', { name: 'Create workspace' }).click()
  await page.getByLabel('Region', { exact: true }).selectOption('Ashanti Region'); await page.getByLabel('District', { exact: true }).selectOption({ label: 'Ejisu Municipal' })
  await page.getByRole('button', { name: 'Use district' }).click(); await page.getByText('geoBoundaries').first().waitFor(); await settle(); await mapDrawn(); await shot('03-workspace')
})
await step('upload and validate a dataset', async () => {
  await nav('Datasets')
  await page.locator('input[type=file]').setInputFiles({ name: 'clinics.csv', mimeType: 'text/csv', buffer: Buffer.from('name,latitude,longitude\nClinic A,6.72,-1.45\nClinic B,6.70,-1.40\n') })
  await page.getByLabel('Category').selectOption('other'); await page.getByLabel('Data source').fill('Test file'); await page.getByRole('button', { name: 'Upload and validate' }).click()
  await page.getByRole('dialog').getByText('EPSG:4326', { exact: true }).waitFor(); await settle(); await shot('04-dataset'); await page.keyboard.press('Escape')
})
await step('create the demonstration workspace', async () => {
  await nav('Workspaces'); await page.getByRole('button', { name: 'Create demonstration' }).click()
  await page.waitForURL('**/dashboard', { timeout: 60_000 }); await page.getByText('DEMONSTRATION DATA').first().waitFor(); await settle(); await shot('05-dashboard')
})
await step('criteria page and editor', async () => { await nav('Criteria'); await shot('06-criteria'); await page.getByRole('button', { name: 'Edit Distance from water bodies' }).click(); await page.waitForTimeout(300); await shot('07-criterion-editor'); await page.getByRole('button', { name: 'Cancel' }).click() })
await step('AHP recalculates and saves', async () => {
  await nav('AHP weighting'); const cr = page.getByText('consistency ratio', { exact: true }).locator('..'); await cr.waitFor(); const before = await cr.textContent()
  await page.getByLabel('Distance from water bodies compared with Soil characteristics').selectOption('5'); for (let i = 0; (await cr.textContent()) === before; i++) { if (i > 50) throw new Error('the ratio did not change'); await page.waitForTimeout(100) }
  await page.getByLabel('Name', { exact: true }).fill('E2E weights'); await page.getByLabel('Source of judgments').fill('Automated test'); await page.getByRole('button', { name: 'Save configuration' }).click(); await page.getByText('Configuration saved').waitFor(); await settle(); await shot('08-ahp')
})
await step('analysis wizard', async () => {
  await nav('Run analysis')
  for (let i = 0; i < 8; i++) { if (i === 4) await shot('09-wizard'); if (i === 7) await page.getByLabel('Cell size (m)').fill('60'); await page.getByRole('button', { name: 'Continue' }).click() }
  await page.getByLabel('Analysis name').fill('E2E baseline'); await page.getByRole('button', { name: 'Run analysis' }).click(); await page.waitForURL('**/results/*')
  await page.getByText('Why this score?').waitFor({ timeout: 60_000 })
})
await step('explain a location', async () => {
  await settle(); const box = await page.getByRole('application').boundingBox(), table = page.getByRole('columnheader', { name: 'Adds' })
  // On a slow computer the map may still be moving to the study area, so click again if nothing was found.
  for (let i = 0; i < 5 && !(await table.isVisible()); i++) { await page.mouse.click(box.x + box.width * 0.57, box.y + box.height * 0.32); await table.waitFor({ timeout: 3000 }).catch(() => {}) }
  await table.waitFor(); await settle(); await mapDrawn(); await shot('10-results', true)
})
await step('candidate areas', async () => { await page.getByRole('tab', { name: /Candidate areas/ }).click(); await settle(); await mapDrawn(); await shot('11-candidates', true) })
await step('method', async () => { await page.getByRole('tab', { name: 'Weights and method' }).click(); await shot('12-method') })
await step('sensitivity', async () => {
  await page.getByRole('tab', { name: 'Sensitivity' }).click(); await page.getByRole('button', { name: 'Run test' }).click(); await page.getByText('Which weights matter most').waitFor(); await settle(); await shot('13-stability', true)
  await page.getByLabel('Scenario name').fill('Water given priority'); await page.locator('input[type=range]').first().fill('50'); await page.getByRole('button', { name: 'Recalculate' }).click(); await page.getByLabel('Comparison layer').waitFor(); await settle(); await shot('14-scenario', true)
})
await step('exports', async () => { const d = page.waitForEvent('download'); await page.getByLabel('Export results').selectOption('classes.tif'); const f = (await d).suggestedFilename(); if (f !== 'DEMO_classes.tif') throw new Error(f) })
await step('PDF report', async () => { const d = page.waitForEvent('download'); await page.getByRole('button', { name: 'PDF report' }).click(); await (await d).saveAs(`${out}/report.pdf`) })
await step('GIS explorer', async () => {
  await nav('GIS explorer'); await page.getByRole('button', { name: 'Show [SYNTHETIC] Rivers' }).click(); await page.getByRole('button', { name: 'Show [SYNTHETIC] Elevation model' }).click(); await page.getByTestId('raster-range').waitFor(); await settle(); await mapDrawn()
  await page.getByRole('button', { name: 'Measure distance' }).click(); const b = await page.getByRole('application').boundingBox(); await page.mouse.click(b.x + 200, b.y + 300); await page.mouse.click(b.x + 400, b.y + 350); await page.getByText(/^[\d.]+ km$/).first().waitFor(); await shot('15-explorer')
  const d = page.waitForEvent('download'); await page.getByRole('button', { name: 'Export map image' }).click(); await (await d).saveAs(`${out}/map-export.png`)
})
await step('reports, results and settings', async () => { await nav('Reports'); await page.getByText('Suitability assessment: E2E baseline').waitFor(); await nav('Results'); await shot('16-results-list'); await nav('Settings') })
await step('mobile layout has no sideways scroll', async () => {
  await page.setViewportSize({ width: 390, height: 800 })
  for (const p of ['/app/dashboard', '/app/criteria', '/app/results', '/app/mcda', '/']) { await page.goto(APP + p); await settle(); const w = await page.evaluate(() => document.documentElement.scrollWidth); if (w > 391) { const el = await page.evaluate(() => [...document.querySelectorAll('main *, header *')].filter((e) => e.getBoundingClientRect().right > 392 && !e.closest('.overflow-x-auto')).slice(0, 4).map((e) => e.className.toString().slice(0, 80)).join(' ; ')); throw new Error(`${p} is ${w}px wide: ${el}`) } }
  await shot('17-mobile')
})
await browser.close()
console.log(problems.length ? `Browser problems:\n${[...new Set(problems)].join('\n')}` : 'No browser errors')
process.exit(problems.length ? 1 : 0)
