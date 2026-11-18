/** Isolated local smoke for the workbench assistant; never touches user data. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { _electron as electron } from 'playwright-core'

const newline = String.fromCharCode(10)
const base = [
  '1=C', '4/4', '1 2 3 4 |', '2 3 4 5 |', '3 4 5 6 |',
  '4 5 6 7 |', "5 6 7 1 |", "6 7 1 2 |", '',
].join(newline)
const changed = [
  '1=C', '4/4', '2 2 3 4 |', '2 3 4 5 |', '4 4 5 6 |',
  '4 5 6 7 |', "6 6 7 1 |", "6 7 1 2 |", '',
].join(newline)
const firstApplied = [
  '1=C', '4/4', '2 2 3 4 |', '2 3 4 5 |', '3 4 5 6 |',
  '4 5 6 7 |', "5 6 7 1 |", "6 7 1 2 |", '',
].join(newline)
const finalApplied = [
  '1=C', '4/4', '2 2 3 4 |', '2 3 4 5 |', '4 4 5 6 |',
  '4 5 6 7 |', "5 6 7 1 |", "6 7 1 2 |", '',
].join(newline)
const work = mkdtempSync(join(tmpdir(), 'score-trans-assistant-smoke-'))
const userData = join(work, 'electron')
const dataDir = join(work, 'data')
mkdirSync(userData, { recursive: true })
writeFileSync(join(userData, 'storage-paths.json'), JSON.stringify({
  dataDir, cacheDir: join(work, 'cache'),
}))
const context = {
  batch_id: null, page_id: '', page_index: 0, page_name: '', jianpu_text: base,
  text_hash: createHash('sha256').update(base).digest('hex'), selection: null,
  diagnostics: [], locale: 'zh-CN',
}
const content = [
  '# 安全检查',
  '<script>window.__assistantXss = true</script>',
  '<img src=x onerror="window.__assistantXss=true">',
  '[外部链接](https://example.com)',
  '```text\n<think>代码示例</think>\n```',
  `<think>${Array.from({ length: 30 }, (_, index) => `第一轮推理 ${index + 1}`).join(newline)}</think>`,
  '<think>第二轮检查摘要</think>',
  `\`\`\`jianpu\n${changed}\n\`\`\``,
].join('\n\n')
execFileSync(resolve('../.venv/Scripts/python.exe'), ['-c', `
import os
from score_trans.dao.ai.chat_dao import AiChatDao
dao = AiChatDao()
session = dao.create_session('assistant-smoke', '修改第一个音')
run = dao.create_run('assistant-run', session.id, client_request_id='assistant-smoke-request', user_content='修改第一个音', provider='fake', model='smoke-model', owner_id='test', title_if_empty='修改第一个音', context_json=os.environ['CONTEXT_JSON'])
dao.finish_run(run.id, status='completed', assistant_content=os.environ['CONTENT'], duration_ms=1250, usage_json='{"total_tokens": 14, "prompt_tokens": 10, "completion_tokens": 4}')
`], {
  env: {
    ...process.env,
    PYTHONPATH: resolve('../backend'),
    SCORE_TRANS_DATA_DIR: dataDir,
    SCORE_TRANS_API_TOKEN: '0123456789abcdef0123456789abcdef',
    CONTEXT_JSON: JSON.stringify(context),
    CONTENT: content,
  },
})

let app
const watchdog = setTimeout(() => {
  if (app) void app.close()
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
    timeout: 30000,
  })
  const page = await app.firstWindow({ timeout: 30000 })
  const pageErrors = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
  await page.locator('.app-shell').waitFor({ timeout: 30000 })
  await page.evaluate(() => localStorage.setItem('score-trans-theme-mode', 'dark'))
  await page.reload()
  await page.locator('.app-shell.theme-dark').waitFor({ timeout: 30000 })
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await page.locator('.editor-textarea').fill(base)
  await page.locator('.ai-fab').focus()
  await page.keyboard.press('Enter')
  await page.locator('.ai-panel').waitFor({ state: 'visible' })

  assert.equal(await page.locator('.ai-md script, .ai-md img').count(), 0)
  assert.equal(await page.evaluate(() => window.__assistantXss), undefined)
  assert.equal(await page.locator('.ai-md a').getAttribute('target'), '_blank')
  assert.ok((await page.locator('.ai-md pre').filter({ hasText: '代码示例' }).innerText()).includes('<think>代码示例</think>'))
  assert.equal(await page.locator('details.ai-think').count(), 1)
  await page.locator('details.ai-think summary').click()
  const thinkMetrics = await page.locator('.ai-think-body').evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
    overflowY: getComputedStyle(element).overflowY,
  }))
  assert.ok(thinkMetrics.clientHeight <= 168)
  assert.ok(thinkMetrics.scrollHeight > thinkMetrics.clientHeight)
  assert.equal(thinkMetrics.overflowY, 'auto')
  await page.locator('details.ai-think summary').click()
  await page.locator('.ai-message.assistant').hover()
  await page.locator('.ai-message.assistant > .ai-message-actions').waitFor({ state: 'visible' })
  assert.equal(await page.locator('.ai-message.assistant > .ai-message-actions button').count(), 3)
  assert.ok(!(await page.locator('.ai-message.assistant').innerText()).includes('复制代码 1'))
  await page.locator('.ai-messages').evaluate((element) => { element.scrollTop = element.scrollHeight })
  await page.locator('.ai-panel').screenshot({ path: resolve('../tmp/ai-message-toolbar.png') })
  assert.ok((await page.locator('.ai-run-meta').innerText()).includes('smoke-model'))
  assert.ok((await page.locator('.ai-run-meta').innerText()).includes('14 tokens'))

  const composer = page.locator('.ai-compose textarea')
  await composer.fill('需要保留的草稿')
  await page.keyboard.press('Escape')
  await page.locator('.ai-panel').waitFor({ state: 'hidden' })
  await page.locator('.ai-fab').focus()
  await page.keyboard.press('Enter')
  await page.locator('.ai-panel').waitFor({ state: 'visible' })
  assert.equal(await composer.inputValue(), '需要保留的草稿')
  await composer.fill('')

  await page.locator('.ai-session-search input').fill('不存在的标题')
  assert.ok((await page.locator('.ai-empty-small').innerText()).includes('暂无对话'))
  await page.locator('.ai-session-search input').fill('修改第一个音')
  await page.locator('.ai-session-list').getByText('修改第一个音', { exact: true }).waitFor()
  await page.locator('button[title="重命名"]').click()
  await page.locator('.n-modal input').fill('重命名后的对话')
  await page.getByRole('button', { name: '确定', exact: true }).click()
  await page.locator('.n-modal').waitFor({ state: 'hidden' })
  await page.locator('.ai-session-search input').fill('')
  await page.locator('.ai-session-list').getByText('重命名后的对话', { exact: true }).waitFor()

  await page.locator('.ai-edit-proposal').click()
  await page.locator('.inline-review').waitFor({ state: 'visible' })
  await page.locator('.ai-panel').waitFor({ state: 'hidden' })
  assert.equal(await page.locator('.inline-hunk-actions').count(), 3)
  assert.ok(await page.locator('.inline-diff-line.removed').count() > 0)
  assert.ok(await page.locator('.inline-diff-line.added').count() > 0)
  await page.locator('.inline-review').screenshot({ path: resolve('../tmp/ai-hunks-review.png') })
  await page.locator('.theme-dark').waitFor({ state: 'attached' })
  await page.locator('.inline-review').screenshot({ path: resolve('../tmp/ai-hunks-review-dark.png') })

  await page.getByRole('button', { name: '保留第 1 段', exact: true }).click()
  const apply = page.locator('.review-keep-selected')
  await page.waitForFunction(() => {
    const button = document.querySelector('.review-keep-selected')
    return button && !button.disabled
  })
  await apply.click()
  assert.equal(await page.locator('.inline-hunk-actions').count(), 2)
  assert.ok(await page.locator('.inline-diff-line.context').filter({ hasText: '2 2 3 4 |' }).count())

  // Re-entering from chat keeps the remaining hunks and their review state intact.
  await page.locator('.ai-fab').focus()
  await page.keyboard.press('Enter')
  await page.locator('.ai-panel').waitFor({ state: 'visible' })
  await page.locator('.ai-edit-proposal').click()
  await page.locator('.inline-review').waitFor({ state: 'visible' })
  assert.equal(await page.locator('.inline-hunk-actions').count(), 2)

  // Discarding the whole review rolls back earlier partial writes as one transaction.
  await page.locator('.review-discard-all').click()
  await page.locator('.inline-review').waitFor({ state: 'hidden' })
  assert.equal(await page.locator('.editor-textarea').inputValue(), base)
  await page.locator('.ai-fab').focus()
  await page.keyboard.press('Enter')
  await page.locator('.ai-panel').waitFor({ state: 'visible' })
  assert.ok((await page.locator('.ai-message.assistant').innerText()).includes('安全检查'))
  assert.equal(await page.locator('details.ai-think').count(), 1)
  await page.locator('.ai-edit-proposal').click()
  await page.locator('.inline-review').waitFor({ state: 'visible' })
  await page.getByRole('button', { name: '保留第 1 段', exact: true }).click()
  await page.waitForFunction(() => {
    const button = document.querySelector('.review-keep-selected')
    return button && !button.disabled
  })
  await apply.click()
  assert.equal(await page.locator('.inline-hunk-actions').count(), 2)

  await page.getByRole('button', { name: '保留第 1 段', exact: true }).click()
  await page.getByRole('button', { name: '撤消第 2 段', exact: true }).click()
  await page.waitForFunction(() => {
    const button = document.querySelector('.review-keep-selected')
    return button && !button.disabled
  })
  await apply.click()
  assert.equal(await page.locator('.editor-textarea').inputValue(), finalApplied)
  await page.locator('.inline-review').waitFor({ state: 'hidden' })
  await page.locator('.ai-fab').focus()
  await page.keyboard.press('Enter')
  await page.locator('.ai-panel').waitFor({ state: 'visible' })
  assert.ok((await page.locator('.ai-message.assistant').innerText()).includes('安全检查'))
  assert.equal(await page.locator('details.ai-think').count(), 1)
  await page.getByRole('button', { name: '撤销上次 AI 修改', exact: true }).click()
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('.editor-textarea').inputValue(), firstApplied)
  assert.deepEqual(pageErrors, [])
  await app.close()
  console.log('ASSISTANT_SMOKE_OK', JSON.stringify({
    sanitized: true, keyboard: true, draft: true, rename: true,
    applied: true, discarded: true, historyRetained: true, undone: true,
  }))
} catch (error) {
  console.error(error)
  if (app) await app.close().catch(() => {})
  process.exitCode = 1
} finally {
  clearTimeout(watchdog)
}
