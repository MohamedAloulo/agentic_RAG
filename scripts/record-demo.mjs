// Records a short GreenSpec demo: import spec -> evaluate -> inspect -> tighten budget -> over budget.
//
// Usage (with the stack running, e.g. `docker compose up`):
//   npm i -D playwright && npx playwright install chromium
//   node scripts/record-demo.mjs http://localhost:8080 examples/spec.yaml
// Writes video/demo.webm. Convert for the README with ffmpeg:
//   ffmpeg -i video/demo.webm -c:v libx264 -pix_fmt yuv420p -movflags +faststart assets/demo.mp4
//   ffmpeg -i assets/demo.mp4 -vf "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse" assets/demo.gif
import { chromium } from 'playwright'
import fs from 'node:fs'

const URL = process.argv[2] ?? 'http://localhost:8080'
const SPEC = process.argv[3]
const OUT = 'video'
fs.rmSync(OUT, { recursive: true, force: true })

const W = 1440, H = 900
const browser = await chromium.launch()
const context = await browser.newContext({ viewport: { width: W, height: H }, deviceScaleFactor: 1, recordVideo: { dir: OUT, size: { width: W, height: H } } })
const page = await context.newPage()

// Visible fake cursor (headless video has none).
await page.addInitScript(() => {
  addEventListener('DOMContentLoaded', () => {
    const c = document.createElement('div')
    c.id = '__cursor'
    c.style.cssText = 'position:fixed;left:0;top:0;width:22px;height:22px;z-index:99999;pointer-events:none;transition:transform .08s;' +
      'background:url("data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 24 24%22><path d=%22M3 2l7 19 2.5-7.5L20 11z%22 fill=%22black%22 stroke=%22white%22 stroke-width=%221.5%22/></svg>") no-repeat;'
    document.body.appendChild(c)
    addEventListener('mousemove', e => { c.style.left = e.clientX - 3 + 'px'; c.style.top = e.clientY - 2 + 'px' })
    addEventListener('mousedown', () => { c.style.transform = 'scale(.8)' })
    addEventListener('mouseup', () => { c.style.transform = '' })
  })
})

const wait = ms => page.waitForTimeout(ms)
let pos = { x: W / 2, y: H / 2 }
async function moveTo(locator) {
  await locator.scrollIntoViewIfNeeded()
  const b = await locator.boundingBox()
  const x = b.x + b.width / 2, y = b.y + b.height / 2
  await page.mouse.move(x, y, { steps: 25 })
  pos = { x, y }
}
async function click(locator) { await moveTo(locator); await wait(150); await page.mouse.down(); await page.mouse.up() }

await page.goto(URL, { waitUntil: 'networkidle' })
await page.mouse.move(pos.x, pos.y)
await wait(1200)

// 1. Import the example spec.
const importBtn = page.getByRole('button', { name: 'Import YAML' })
await moveTo(importBtn)
await wait(200)
const [chooser] = await Promise.all([page.waitForEvent('filechooser'), importBtn.click()])
await chooser.setFiles(SPEC)
await wait(1500)

// 2. Scroll through the imported use cases, then evaluate.
async function smoothScroll(top, ms = 1400) {
  await page.evaluate(t => window.scrollTo({ top: t, behavior: 'smooth' }), top)
  await wait(ms)
}
const evaluate = page.getByRole('button', { name: /Evaluate spec/ })
const bottom = await page.evaluate(() => document.body.scrollHeight - innerHeight)
await smoothScroll(bottom / 2, 1300)
await smoothScroll(bottom, 1100)
await click(evaluate)
await page.getByText(/carbon budget/).first().waitFor()
await wait(400)
await smoothScroll(0, 1300)
await moveTo(page.locator('.budget-result'))
await wait(1500)

// 3. Look at the report: footprint vs baseline, then the decisions.
await moveTo(page.locator('.impact-row').nth(1))
await wait(1200)
await smoothScroll(420, 1300)
const alts = page.locator('.alternatives summary').first()
if (await alts.count()) { await click(alts); await wait(1600) }
await smoothScroll(0, 1100)

// 4. Download routing.yaml.
const routing = page.getByRole('button', { name: 'Routing YAML' })
const [dl] = await Promise.all([page.waitForEvent('download'), click(routing)])
await wait(900)

// 5. Tighten the carbon budget -> over budget (Enter submits the form, no jump).
const budget = page.getByLabel('Annual carbon budget')
await click(budget)
await page.keyboard.press('Control+A')
await page.keyboard.type('1000', { delay: 130 })
await wait(500)
await page.keyboard.press('Enter')
await page.getByText('Over carbon budget').waitFor()
await moveTo(page.locator('.budget-result'))
await wait(2800)

const video = page.video()
await context.close()
await browser.close()
fs.renameSync(await video.path(), OUT + '/demo.webm')
console.log('saved', OUT + '/demo.webm', 'download:', dl.suggestedFilename())
