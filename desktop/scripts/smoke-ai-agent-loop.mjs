/** End-to-end agent self-repair using a local OpenAI-compatible server. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import http from 'node:http'
import { _electron as electron } from 'playwright-core'

const base = '1=C\n4/4\n[1+3+5] |\n'
const changed = '1=C\n4/4\n[1+3+5] 2 3 4 |\n'
const invalid = '```jianpu\n1=C\n4/4\n[1,3,5] |\n```'
const valid = `\`\`\`jianpu\n${changed}\n\`\`\``
let providerCalls = 0
const server = http.createServer((req, res) => {
  if (req.method !== 'POST' || !req.url?.endsWith('/chat/completions')) {
    res.writeHead(404).end()
    return
  }
  providerCalls += 1
  const content = providerCalls === 1 ? invalid : valid
  const write = () => {
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    res.write(`data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`)
    res.write(`data: ${JSON.stringify({ choices: [{ delta: {}, finish_reason: 'stop' }], usage: { total_tokens: 10 } })}\n\n`)
    res.end('data: [DONE]\n\n')
  }
  if (providerCalls === 1) write()
  else setTimeout(write, 300)
})
await new Promise((resolveListen) => server.listen(0, '127.0.0.1', resolveListen))
const address = server.address()
const baseURL = `http://127.0.0.1:${address.port}/v1`
const work = mkdtempSync(join(tmpdir(), 'score-trans-agent-loop-'))
const userData = join(work, 'electron')
const dataDir = join(work, 'data')
mkdirSync(userData, { recursive: true })
writeFileSync(join(userData, 'storage-paths.json'), JSON.stringify({
  dataDir, cacheDir: join(work, 'cache'),
}))
execFileSync(resolve('../.venv/Scripts/python.exe'), ['-c', `
import os
from score_trans.dao.settings.settings_dao import SettingsDao
settings = SettingsDao()
settings.set('assistant_api_key', 'local-test')
settings.set('assistant_base_url', os.environ['ASSISTANT_URL'])
settings.set('assistant_model', 'agent-test')
`], {
  env: {
    ...process.env,
    PYTHONPATH: resolve('../backend'),
    SCORE_TRANS_DATA_DIR: dataDir,
    SCORE_TRANS_API_TOKEN: '0123456789abcdef0123456789abcdef',
    ASSISTANT_URL: baseURL,
  },
})
let app
const watchdog = setTimeout(() => {
  if (app) void app.close()
  server.close()
  process.exit(1)
}, 90000)
try {
  app = await electron.launch({
    executablePath: resolve('node_modules/electron/dist/electron.exe'),
    args: ['.'],
    env: {
      ...process.env,
      SCORE_TRANS_ELECTRON_USER_DATA_DIR: userData,
      SCORE_TRANS_UPDATE_MANIFEST_URL: 'http://127.0.0.1:9/latest.json',
    },
  })
  const page = await app.firstWindow({ timeout: 30000 })
  const pageErrors = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await page.locator('.app-shell').waitFor({ timeout: 30000 })
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await page.locator('.editor-textarea').fill(base)
  await page.locator('.ai-fab').click()
  await page.getByRole('button', { name: '检查并修复当前页', exact: true }).click()
  await page.locator('.ai-message.assistant:not(.pending)').waitFor({ state: 'visible', timeout: 15000 })
  await page.getByText('已自动修正 1 轮', { exact: true }).waitFor({ timeout: 15000 })
  const answer = await page.locator('.ai-message.assistant:not(.pending)').innerText()
  assert.ok(answer.includes('[1+3+5] 2 3 4'))
  assert.ok(!answer.includes('[1,3,5]'))
  assert.equal(providerCalls, 2)
  assert.deepEqual(pageErrors, [])

  await page.locator('.ai-edit-proposal').click()
  await page.locator('.inline-review').waitFor({ state: 'visible' })
  const keepAll = page.getByRole('button', { name: '全部保留', exact: true })
  await page.waitForFunction(() => {
    const button = document.querySelector('.review-keep-all')
    return button && !button.disabled
  })
  await keepAll.click()
  await page.locator('.inline-review').waitFor({ state: 'hidden' })
  assert.equal(await page.locator('.editor-textarea').inputValue(), changed)
  await app.close()
  console.log('AGENT_LOOP_SMOKE_OK', JSON.stringify({ providerCalls, repaired: true, applied: true }))
} catch (error) {
  console.error(error)
  if (app) await app.close().catch(() => {})
  process.exitCode = 1
} finally {
  clearTimeout(watchdog)
  await new Promise((resolveClose) => server.close(resolveClose))
}
