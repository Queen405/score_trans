import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createServer } from 'node:http'
import { once } from 'node:events'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const root = fileURLToPath(new URL('../../', import.meta.url))
const renderer = join(root, 'desktop/out/renderer')
const python = join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const token = randomBytes(32).toString('hex')

/** 测试只提供构建出的界面与静态资源，后端沿用真实路由和临时 SQLite 数据。 */
async function openRenderer(t) {
  const server = createServer(async (req, res) => {
    const path = new URL(req.url, 'http://localhost').pathname
    const file = path === '/' ? 'index.html' : path.slice(1)
    if (file !== 'index.html' && !/^assets\/[\w.-]+$/.test(file)) return res.writeHead(404).end()
    const types = { js: 'text/javascript', css: 'text/css', html: 'text/html', png: 'image/png', otf: 'font/otf' }
    try {
      const body = await readFile(join(renderer, file))
      res.writeHead(200, { 'Content-Type': types[file.split('.').at(-1)] }).end(body)
    } catch { res.writeHead(404).end() }
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(() => server.close())
  return 'http://127.0.0.1:' + server.address().port
}

async function startBackend(t, origin, reviewUrl, failPreview) {
  const temp = await mkdtemp(join(tmpdir(), 'score-trans-workspace-'))
  const child = spawn(python, ['-c', [
    'from score_trans.utils.env import load_project_env',
    'from pathlib import Path',
    "load_project_env(Path('backend/score_trans/config/env.example'))",
    ...(reviewUrl ? [
      'import json, urllib.request',
      'from score_trans.exec.ai.actions import AiActions',
      'from score_trans.models.ai.schemas import AiMeasureReviewResponse',
      'def inspect(self, req):',
      '    with urllib.request.urlopen(' + JSON.stringify(reviewUrl) + ', data=req.model_dump_json().encode(), timeout=30) as res:',
      '        return [AiMeasureReviewResponse(**row) for row in json.load(res)]',
      'AiActions.review_measure = inspect',
    ] : []),
    ...(failPreview ? [
      'from score_trans.models.common.errors import SystemHeightError',
      'from score_trans.services.render.render_service import PublicationRenderService',
      'def too_tall(*args, **kwargs):',
      '    raise SystemHeightError("test: system exceeds page height")',
      'PublicationRenderService.render_scores_a4_svg_pages = too_tall',
    ] : []),
    'import uvicorn',
    "uvicorn.run('score_trans.api.app:create_app', factory=True, host='127.0.0.1', port=0)",
  ].join('\n')], {
    cwd: root, windowsHide: true, env: {
      ...process.env, PYTHONPATH: 'backend', PYTHONDONTWRITEBYTECODE: '1',
      SCORE_TRANS_API_AUTH_DISABLED: '0', SCORE_TRANS_API_TOKEN: token,
      SCORE_TRANS_CORS_ORIGINS: origin, SCORE_TRANS_DATA_DIR: join(temp, 'data'),
      SCORE_TRANS_CACHE_DIR: join(temp, 'cache'), SCORE_TRANS_WORKDIR: join(temp, 'cache'),
      PYTHONUTF8: '1',
    },
  })
  t.after(async () => {
    if (child.exitCode === null && child.signalCode === null && child.pid) {
      const stopped = once(child, 'exit')
      child.kill()
      await stopped
    }
    await rm(temp, { recursive: true, maxRetries: 3 })
  })
  child.stdout.resume()
  return new Promise((resolve, reject) => {
    let startup = ''
    child.once('error', reject)
    child.once('exit', () => reject(new Error(startup.slice(-1200))))
    child.stderr.on('data', bytes => {
      startup = (startup + bytes.toString()).slice(-4096)
      const url = startup.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/)
      if (url) resolve(url[1])
    })
  })
}

async function openWorkspace(t, viewport, reviewUrl, failPreview = false) {
  const origin = await openRenderer(t)
  const baseURL = await startBackend(t, origin, reviewUrl, failPreview)
  const browser = await chromium.launch({ channel: 'msedge', headless: true })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport })
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('pageerror', e => { errors.push(e.message); console.error(e.message, e.stack?.slice(0, 600)) })
  await page.addInitScript(({ baseURL, token }) => {
    window.api = {
      getBackendConnection: async () => ({ baseURL, token }),
      getVersion: async () => '1.0.0', checkForUpdate: async () => ({ hasUpdate: false }),
      getStoragePaths: async () => ({ dataDir: '', cacheDir: '', configPath: '' }),
      getLocale: async () => 'zh-CN', setLocale: async () => {},
      isMaximized: async () => false, onMaximizedChanged: () => () => {},
      notifyCloseListenerReady: async () => {}, onCloseRequested: () => () => {},
    }
  }, { baseURL, token })
  await page.goto(origin)
  const workspace = page.locator('.workspace')
  const button = name => workspace.getByRole('button', { name, exact: true })
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  return { page, workspace, button, errors, baseURL }
}

test('窄工作台保持单行，切换即时渲染不影响页码和八度操作', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1200, height: 800 })
  const history = button('历史记录')
  assert.equal(await history.getAttribute('aria-expanded'), 'false')
  assert.equal(await history.getAttribute('title'), '展开历史侧栏')
  await history.click()
  await workspace.locator('#workspace-history.open').waitFor()
  assert.equal(await history.getAttribute('aria-expanded'), 'true')
  assert.equal(await history.getAttribute('title'), '收起历史侧栏')
  const toolbar = workspace.locator('.ws-toolbar')
  const live = button('即时渲染')
  assert.equal(await toolbar.getByRole('button', { name: '即时渲染' }).count(), 0)
  for (const name of ['谱面排版', '历史版本', '重置', '即时渲染']) {
    const command = button(name)
    assert.equal(await command.getAttribute('title'), name)
    assert.ok(await command.locator('svg').isVisible())
    assert.ok(await command.getByText(name, { exact: true }).isHidden())
  }
  assert.ok(await button('导出 PDF').isVisible())
  assert.ok(await toolbar.evaluate(el => {
    const left = el.querySelector('.ws-toolbar-left').getBoundingClientRect()
    const right = el.querySelector('.ws-toolbar-actions').getBoundingClientRect()
    return el.scrollWidth <= el.clientWidth && left.top < right.bottom && right.top < left.bottom
  }))
  await button('新建简谱').click()
  const score = Array.from({ length: 8 }, (_, i) => `// @page ${i + 1}\n1=C 4/4\n1 2 3 4 |`).join('\n')
  await workspace.locator('.editor-shell textarea').fill(score)
  await workspace.getByRole('textbox', { name: '源码页码' }).waitFor()
  const actions = workspace.locator('.editor-page-actions')
  const [toggle, up, down] = await Promise.all([live, button('升八度'), button('降八度')].map(el => el.boundingBox()))
  assert.ok(toggle.x + toggle.width <= up.x && up.x + up.width <= down.x)
  assert.ok(await actions.evaluate(el => el.parentElement.scrollWidth <= el.parentElement.clientWidth))
  await live.click()
  assert.equal(await live.getAttribute('aria-pressed'), 'false')
  assert.equal(await workspace.locator('.live-preview').count(), 0)
  // 鼠标移开后按钮仍保留焦点，不能继续显示开启时的底色。
  await page.mouse.move(1, 1)
  await page.waitForFunction(() => {
    const el = document.activeElement
    return el.matches('.editor-commands [aria-pressed="false"]')
      && getComputedStyle(el).backgroundColor === 'rgba(0, 0, 0, 0)'
  })
  await live.press('Space')
  await workspace.locator('.live-preview').waitFor()
  assert.equal(await live.getAttribute('aria-pressed'), 'true')
  await history.click()
  assert.equal(await history.getAttribute('aria-expanded'), 'false')
  assert.equal(await workspace.locator('#workspace-history.open').count(), 0)
  await page.setViewportSize({ width: 1580, height: 800 })
  await toolbar.getByText('谱面排版', { exact: true }).waitFor()
  await live.getByText('即时渲染', { exact: true }).waitFor()
  assert.deepEqual(errors, [])
})

test('原谱页码按当前批次跳转，越界和取消不切页', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1200, height: 800 })
  const pages = Array.from({ length: 22 }, (_, i) => ({
    input_file_name: `score-${i + 1}.png`, jianpu_text: '1=C 4/4\n1 2 3 4 |',
  }))
  const score = pages.map((p, i) => `// @page ${i + 1}\n${p.jianpu_text}`).join('\n')
  const saved = await page.request.post(baseURL + '/history', {
    headers: { Authorization: 'Bearer ' + token },
    data: { pages, jianpu_text: score },
  })
  assert.ok(saved.ok())
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  const nav = workspace.locator('.ws-toolbar-left .page-nav')
  const field = nav.getByRole('textbox', { name: '原谱页码' })
  const filename = workspace.locator('#workspace-original-pane .panel-filename')
  await field.waitFor()
  assert.equal(await field.inputValue(), '1')
  assert.ok(await nav.getByRole('button', { name: '上一页' }).isDisabled())
  await field.fill('２１')
  assert.equal(await filename.innerText(), 'score-1.png')
  await field.press('Enter')
  assert.equal(await filename.innerText(), 'score-21.png')
  await nav.getByRole('button', { name: '下一页' }).click()
  assert.equal(await field.inputValue(), '22')
  assert.ok(await nav.getByRole('button', { name: '下一页' }).isDisabled())
  await field.fill('23')
  await field.press('Enter')
  assert.equal(await field.getAttribute('aria-invalid'), 'true')
  await field.press('Escape')
  assert.equal(await field.inputValue(), '22')
  assert.equal(await filename.innerText(), 'score-22.png')
  await field.focus()
  await field.press('ArrowUp')
  assert.equal(await field.inputValue(), '21')
  assert.equal(await filename.innerText(), 'score-21.png')
  await field.press('ArrowDown')
  assert.equal(await field.inputValue(), '22')
  await field.fill('0')
  await field.press('Enter')
  assert.equal(await field.getAttribute('aria-invalid'), 'true')
  await field.blur()
  assert.equal(await field.inputValue(), '22')
  assert.equal(await filename.innerText(), 'score-22.png')
  assert.equal(await workspace.locator('.editor-shell textarea').inputValue(), score)
  assert.ok(await workspace.locator('.ws-toolbar').evaluate(el => el.scrollWidth <= el.clientWidth))
  assert.deepEqual(errors, [])
})

test('分谱校对提示从历史恢复并只跟随所属原谱页', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1200, height: 800 })
  const warning = { key: 'warning.movementParts', params: { index: 2, before: 3, after: 4 } }
  const pages = [1, 2].map(n => ({
    input_file_name: 'score-' + n + '.png', jianpu_text: '1=C 4/4\n1 2 3 4 |',
    error_message: n === 1 ? [warning] : [],
  }))
  const saved = await page.request.post(baseURL + '/history', {
    headers: { Authorization: 'Bearer ' + token },
    data: { pages, jianpu_text: pages.map((p, i) => '// @page ' + (i + 1) + '\n' + p.jianpu_text).join('\n') },
  })
  assert.ok(saved.ok())
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  const review = button('待校对')
  await review.click()
  await page.getByText(/第 2 段的分谱结构有变化（3 → 4）/).last().waitFor()
  assert.ok(await workspace.locator('.ws-toolbar').evaluate(el => el.scrollWidth <= el.clientWidth))
  await workspace.locator('.ws-toolbar-left .page-nav').getByRole('button', { name: '下一页' }).click()
  await review.waitFor({ state: 'hidden' })
  assert.deepEqual(errors, [])
})

test('历史侧栏在同一批次内只切换源页，保留草稿且不重新校验', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1560, height: 990 })
  const pages = Array.from({ length: 22 }, (_, i) => ({
    input_file_name: `page-${i + 1}.png`,
    jianpu_text: [0, 1, 10].includes(i) ? '' : '// @part 1 name="A"\n1=C 4/4\n1 2 3 4 |',
  }))
  const score = pages.map((p, i) => `// @page ${i + 1}\n${p.jianpu_text}`).join('\n')
  const saved = await page.request.post(baseURL + '/history', {
    headers: { Authorization: 'Bearer ' + token },
    data: { pages, jianpu_text: score },
  })
  assert.ok(saved.ok())
  const requests = []
  page.on('request', req => {
    const path = new URL(req.url()).pathname
    if (path === '/syntax/validate' || /^\/history\/\d+($|\/save-all$)/.test(path)) requests.push(path)
  })
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  const names = workspace.locator('.hist-page-name')
  const filename = workspace.locator('#workspace-original-pane .panel-filename')
  const editor = workspace.locator('.editor-shell textarea')
  const validated = page.waitForResponse(r => r.url().endsWith('/syntax/validate') && r.request().method() === 'POST')
  await names.nth(1).click()
  assert.ok((await validated).ok())
  const draft = score.replace('1 2 3 4 |', '5 2 3 4 |')
  const updated = page.waitForResponse(r => r.url().endsWith('/syntax/validate') && r.request().method() === 'POST')
  await editor.fill(draft)
  assert.ok((await updated).ok())
  requests.length = 0
  await names.nth(2).click()
  await page.waitForFunction(() => document.querySelector('#workspace-original-pane .panel-filename')?.textContent === 'page-3.png')
  await names.nth(3).dblclick()
  await workspace.locator('.hist-page-item input').press('Escape')
  assert.equal(await filename.innerText(), 'page-3.png')
  await names.nth(2).click()
  await workspace.locator('.hist-page-item').nth(4).locator('.hist-dot').click()
  // 覆盖单击确认和校验防抖两个时间窗。
  await page.waitForTimeout(650)
  assert.equal(await filename.innerText(), 'page-5.png')
  assert.equal(await editor.inputValue(), draft)
  assert.deepEqual(requests, [])
  assert.deepEqual(errors, [])
})

test('源码页码框按分页标记跳转，只显示当前页的小节范围', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1260, height: 900 })
  await button('新建简谱').click()
  const editor = workspace.locator('.editor-shell textarea')
  const score = Array.from({ length: 11 }, (_, i) =>
    `// @page ${i + 1}\n1=C 4/4\n1 2 3 4 | 5 6 7 1 |`,
  ).join('\n')
  await editor.fill(score)
  const nav = workspace.locator('.page-navigator')
  const field = nav.getByRole('textbox', { name: '源码页码' })
  const previous = nav.getByRole('button', { name: '上一页' })
  const next = nav.getByRole('button', { name: '下一页' })
  const checkPage = async n => {
    assert.equal(await field.inputValue(), String(n))
    assert.equal(await nav.getByRole('status').innerText(), `${2 * n - 1}–${2 * n} 小节`)
    assert.equal(await editor.evaluate(el => el.selectionStart), score.indexOf(`// @page ${n}\n`))
  }
  await field.fill('1')
  await field.press('Enter')
  await checkPage(1)
  assert.ok(await previous.isDisabled())
  assert.equal(await nav.locator('.page-total').innerText(), '/ 11')
  assert.ok(await nav.evaluate(el => el.scrollWidth <= el.clientWidth))
  await next.click()
  await checkPage(2)
  await page.keyboard.press('Control+g')
  assert.ok(await field.evaluate(el => el === document.activeElement))
  await field.fill('12')
  await field.press('Enter')
  assert.equal(await field.getAttribute('aria-invalid'), 'true')
  await field.press('Escape')
  await checkPage(2)
  await field.fill('11')
  await field.press('Enter')
  await checkPage(11)
  assert.ok(await next.isDisabled())
  // 短页共用同一个底部滚动位置，仍应能逐页返回。
  await previous.click()
  await checkPage(10)
  await editor.evaluate(el => { el.scrollTop = 0 })
  await page.waitForFunction(() => document.querySelector('.page-navigator input')?.value === '1')
  assert.equal(await editor.inputValue(), score)
  assert.deepEqual(errors, [])
})

test('页码框等待输入法确认，并按不连续的源码页码导航', { timeout: 60_000 }, async t => {
  const { workspace, button, errors } = await openWorkspace(t, { width: 1240, height: 820 })
  await button('新建简谱').click()
  const editor = workspace.locator('.editor-shell textarea')
  const score = [1, 4, 7, 13].map(n => '// @page ' + n + '\n1=C 4/4\n1 2 3 4 |').join('\n')
  await editor.fill(score)
  const field = workspace.getByRole('textbox', { name: '源码页码' })
  await field.fill('７')
  const keyHandledByIme = await field.evaluate(el => {
    const enter = new KeyboardEvent('keydown', {
      key: 'Enter', isComposing: true, bubbles: true, cancelable: true,
    })
    el.dispatchEvent(enter)
    return !enter.defaultPrevented && document.activeElement === el
  })
  assert.ok(keyHandledByIme, '输入法选词时不应抢走回车或焦点')
  await field.press('Enter')
  assert.equal(await editor.evaluate(el => el.selectionStart), score.indexOf('// @page 7'))
  await workspace.locator('.page-navigator').getByRole('button', { name: '下一页' }).click()
  assert.equal(await field.inputValue(), '13')
  await field.fill('2')
  await field.press('Enter')
  assert.equal(await field.getAttribute('aria-invalid'), 'true')
  await field.press('Escape')
  assert.equal(await field.inputValue(), '13')
  assert.equal(await editor.inputValue(), score)
  assert.deepEqual(errors, [])
})

test('视口增高压缩滚动范围后，显式跳转的短页仍是翻页起点', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1240, height: 740 })
  await button('新建简谱').click()
  const editor = workspace.locator('.editor-shell textarea')
  const score = [1, 4, 7, 13].map(n => '// @page ' + n + '\n1=C 4/4\n1 2 3 4 |').join('\n')
  await editor.fill(score)
  const field = workspace.getByRole('textbox', { name: '源码页码' })
  await field.fill('7')
  await field.press('Enter')
  await page.waitForFunction(() => document.querySelector('.editor-shell textarea').scrollTop > 0)
  await page.setViewportSize({ width: 1240, height: 1060 })
  await page.waitForFunction(() => {
    const el = document.querySelector('.editor-shell textarea')
    return el.clientHeight === el.scrollHeight && el.scrollTop === 0
  })
  assert.equal(await field.inputValue(), '7')
  await workspace.locator('.page-navigator').getByRole('button', { name: '下一页' }).click()
  assert.equal(await field.inputValue(), '13')
  assert.equal(await editor.evaluate(el => el.selectionStart), score.indexOf('// @page 13'))
  assert.deepEqual(errors, [])
})

test('工作台真实渲染、局部修改、保存和重开保持分页', { timeout: 90_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1580, height: 1020 })
  let renders = 0
  page.on('request', req => { if (req.url().endsWith('/render/batch-a4')) renders++ })
  await button('新建简谱').click()
  const editor = workspace.locator('.editor-shell textarea')
  await editor.fill('title=分谱回归\n1=C\n4/4\n1 2 3 4 | 5 6 7 1 |')
  await button('渲染').click()
  const zones = workspace.locator('.measure-hot-zone')
  await zones.nth(1).waitFor()
  assert.equal(renders, 1)
  const sibling = await zones.nth(1).getAttribute('x')
  await zones.first().click()
  const draft = workspace.locator('.measure-editor-textarea')
  const text = await draft.inputValue()
  await draft.fill(text.replace('1 2', '3 2'))
  await workspace.locator('.measure-editor-action.is-primary').click()
  await draft.waitFor({ state: 'hidden' })
  const committed = page.waitForResponse(r => r.url().endsWith('/history') && r.request().method() === 'POST')
  await button('保存').click()
  const saved = await (await committed).json()
  assert.match(saved.jianpu_text, /3 2 3 4/)
  assert.equal(await zones.nth(1).getAttribute('x'), sibling)
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await workspace.locator('.hist-toggle').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  await editor.waitFor()
  await page.waitForFunction(() => document.querySelector('.editor-shell textarea')?.value.includes('3 2 3 4'))
  await button('渲染').click()
  await zones.nth(1).waitFor()
  assert.equal(await zones.nth(1).getAttribute('x'), sibling)
  assert.equal(renders, 1)
  // 重开沿用已保存的版面，只有用户主动重排才允许再请求一次整谱。
  const rebuilt = page.waitForResponse(r => r.url().endsWith('/render/batch-a4') && r.request().method() === 'POST')
  await button('重渲染').click()
  assert.ok((await rebuilt).ok())
  await zones.nth(1).waitFor()
  assert.equal(renders, 2)
  assert.deepEqual(errors, [])
})

test('识别区关闭卡片后保存完整批次，切换历史再打开恢复所有卡片', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1560, height: 990 })
  const headers = { Authorization: 'Bearer ' + token }
  const score = '// @page 1\n1=C 4/4\n1 2 3 4 |\n// @page 2\n'
  const pages = [
    { input_file_name: 'A.png', status: 'completed', jianpu_text: '1=C 4/4\n1 2 3 4 |' },
    { input_file_name: 'B.png', status: 'unrecognized', jianpu_text: '' },
  ]
  const other = await page.request.post(baseURL + '/history', {
    headers, data: { pages: [{ input_file_name: 'other.png', jianpu_text: '5 |' }], jianpu_text: '5 |' },
  })
  assert.ok(other.ok())
  const saved = await page.request.post(baseURL + '/history', { headers, data: { pages, jianpu_text: score } })
  assert.ok(saved.ok())
  const batch = await saved.json()
  const tab = name => page.getByRole('button', { name, exact: true }).first().click()
  const cards = page.locator('.recognize-view .upload-card')
  const editor = workspace.locator('.editor-shell textarea')
  await button('历史记录').click()
  const heads = workspace.locator('.hist-batch-head')
  await heads.filter({ hasText: 'A.png' }).click()
  await workspace.locator('.hist-page-item').filter({ hasText: 'A.png' }).click()
  await page.waitForFunction(text => document.querySelector('.editor-shell textarea')?.value === text, score)
  await tab('识别')
  await cards.filter({ hasText: 'B.png' }).waitFor()
  assert.deepEqual(await cards.locator('.upload-name').allTextContents(), ['A.png', 'B.png'])
  await cards.first().locator('.upload-del').click()
  assert.equal(await cards.count(), 1)
  assert.ok(await cards.first().evaluate(el => el.classList.contains('unrecognized')))
  await tab('工作台')
  assert.equal(await editor.inputValue(), score)
  await editor.fill(score.replace('1 2 3 4', '5 2 3 4'))
  const pending = page.waitForResponse(r => r.url().endsWith('/history/' + batch.id + '/save-all') && r.request().method() === 'PATCH')
  await button('保存').click()
  const response = await pending
  assert.ok(response.ok())
  assert.deepEqual((await response.json()).pages.map(p => p.id), batch.pages.map(p => p.id))
  await tab('识别')
  await cards.first().locator('.upload-del').click()
  assert.equal(await cards.count(), 0)
  await page.getByRole('button', { name: '显示全部', exact: true }).click()
  assert.equal(await cards.count(), 2)
  await cards.first().locator('.upload-del').click()
  await tab('工作台')
  await editor.fill(score.replace('1 2 3 4', '6 2 3 4'))
  const automatic = page.waitForResponse(r => r.url().endsWith('/history/' + batch.id + '/save-all') && r.request().method() === 'PATCH')
  await heads.filter({ hasText: 'other.png' }).click()
  await workspace.locator('.hist-page-item').filter({ hasText: 'other.png' }).click()
  assert.ok((await automatic).ok())
  await workspace.locator('.panel-filename', { hasText: 'other.png' }).first().waitFor()
  await heads.filter({ hasText: 'A.png' }).click()
  await workspace.locator('.hist-page-item').filter({ hasText: 'A.png' }).click()
  await workspace.locator('.panel-filename', { hasText: 'A.png' }).first().waitFor()
  assert.match(await editor.inputValue(), /6 2 3 4/)
  await tab('识别')
  assert.equal(await cards.count(), 2)
  assert.deepEqual(errors, [])
})

test('语法谱例在深浅主题下保持相同的白纸和墨色', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1660, height: 970 })
  await page.evaluate(() => localStorage.setItem('score-trans-theme-mode', 'system'))
  await page.reload()
  await page.getByRole('button', { name: '语法', exact: true }).click()
  await page.locator('.syntax-guide .navitem', { hasText: '速查表' }).click()
  await page.locator('.syntax-guide .entry .nm', { hasText: '行尾注释' }).click()
  const preview = page.locator('.inspector .music[role=button]')
  async function checkScore(panel) {
    assert.equal(await panel.evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(255, 255, 255)')
    assert.equal(await panel.locator('svg.score').evaluate(el => getComputedStyle(el).fill), 'rgb(33, 38, 44)')
  }
  for (const colorScheme of ['light', 'dark']) {
    await page.emulateMedia({ colorScheme })
    await page.locator('.theme-' + colorScheme + ' .syntax-guide').waitFor()
    await checkScore(preview)
    await preview.click()
    await checkScore(page.locator('.syntax-guide dialog[open] .music'))
    await page.keyboard.press('Escape')
  }
  assert.deepEqual(errors, [])
})

test('暗色模式下编辑标记按钮的文字和图标使用工作台亮蓝色', { timeout: 60_000 }, async t => {
  const { page, button, workspace, baseURL, errors } = await openWorkspace(t, { width: 1560, height: 990 })
  await page.evaluate(() => localStorage.setItem('score-trans-theme-mode', 'dark'))
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  const headers = { Authorization: 'Bearer ' + token }
  const buffer = await readFile(join(root, 'desktop/src/renderer/src/assets/icon.png'))
  const upload = await page.request.post(baseURL + '/files/upload', {
    headers, multipart: { file: { name: 'score.png', mimeType: 'image/png', buffer } },
  })
  assert.ok(upload.ok())
  const source = { input_file_name: 'score.png', input_file_id: (await upload.json()).file_id }
  const saved = await page.request.post(baseURL + '/history', { headers, data: { pages: [source], jianpu_text: '' } })
  assert.ok(saved.ok())
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  const edit = button('编辑标记')
  await edit.waitFor()
  for (const element of [edit, edit.locator('svg')]) {
    assert.equal(await element.evaluate(el => getComputedStyle(el).color), 'rgb(117, 190, 255)')
  }
  assert.deepEqual(errors, [])
})

test('主题切换从左上向右下过渡，跟随系统时只在实际变色时播放', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1200, height: 760 })
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' })
  await page.getByRole('button', { name: '设置', exact: true }).click()
  await page.locator('.sv-category-button', { hasText: '界面与外观' }).click()
  const choose = name => page.getByRole('radio', { name, exact: true }).click()
  await page.evaluate(() => {
    window.sweeps = []
    document.addEventListener('animationstart', event => {
      if (event.animationName !== 'appearance-sweep') return
      const sweep = document.getAnimations().find(a => a.animationName === event.animationName)
      window.sweeps.push(sweep.effect.getKeyframes().map(frame =>
        frame.webkitMaskPositionX + ' ' + frame.webkitMaskPositionY,
      ))
    })
  })
  async function settled(theme, count) {
    await page.locator('.app-shell.theme-' + theme).waitFor()
    await page.waitForFunction(() => !document.documentElement.matches(':active-view-transition'))
    assert.equal(await page.evaluate(() => window.sweeps.length), count)
  }
  await choose('深色')
  await settled('dark', 1)
  assert.deepEqual(await page.evaluate(() => window.sweeps[0]), ['100% 100%', '0% 0%'])
  await choose('浅色')
  await settled('light', 2)
  await choose('跟随系统')
  await settled('light', 2)
  await page.emulateMedia({ colorScheme: 'dark' })
  await settled('dark', 3)
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' })
  await settled('light', 3)

  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.locator('.sv-theme-tiles').evaluate(async tiles => {
    for (const mode of ['dark', 'light', 'dark']) {
      tiles.querySelector('.sample-' + mode).click()
      await Promise.resolve()
    }
  })
  await page.locator('.app-shell.theme-dark').waitFor()
  await page.locator('.settings-view').getByRole('button', { name: '取消', exact: true }).click()
  await page.locator('.app-shell.theme-light').waitFor()
  await page.waitForFunction(() => !document.documentElement.matches(':active-view-transition'))
  assert.deepEqual(errors, [])
})

test('语法和设置导航侧栏常驻，快捷键和窄窗口不会隐藏目录', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1200, height: 800 })
  for (const [tab, selector, heading] of [
    ['语法', '#syntax-directory', '快速开始'],
    ['设置', '#settings-navigation', '界面与外观'],
  ]) {
    await page.setViewportSize({ width: 1200, height: 800 })
    await page.getByRole('button', { name: tab, exact: true }).click()
    const nav = page.locator(selector)
    await nav.waitFor()
    for (const key of ['Control+b', 'Meta+b']) {
      await page.keyboard.press(key)
      assert.ok(await nav.isVisible(), tab + key)
    }
    await page.setViewportSize({ width: 800, height: 700 })
    await nav.getByRole('button', { name: heading }).click()
    await page.keyboard.press('Control+f')
    assert.ok(await page.locator('input:focus').count())
    await page.keyboard.press('Escape')
    assert.ok(await nav.isVisible())
    assert.equal(await nav.locator('button').filter({ hasText: 'English' }).count(), 0)
    assert.equal(await nav.getByRole('button', { name: '键盘快捷键' }).count(), 0)
  }
  assert.deepEqual(errors, [])
})

test('语言切换在预览时播放过渡，取消不保存，保存不重复播放', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1200, height: 760 })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.evaluate(() => {
    window.sweepCount = 0
    document.addEventListener('animationstart', event => {
      if (event.animationName === 'appearance-sweep') window.sweepCount++
    })
  })
  const choose = name => page.getByRole('radio', { name, exact: true }).click()
  async function preview(language, count) {
    await page.locator('.settings-view[lang="' + language + '"]').waitFor()
    await page.waitForFunction(() => !document.documentElement.matches(':active-view-transition'))
    assert.equal(await page.evaluate(() => window.sweepCount), count)
  }
  const settings = page.getByRole('button', { name: '设置', exact: true })
  await settings.click()
  await page.locator('.sv-category-button', { hasText: '界面与外观' }).click()
  await choose('English')
  await preview('en-US', 1)
  await choose('简体中文')
  await preview('zh-CN', 2)
  await choose('English')
  await preview('en-US', 3)
  await page.locator('.settings-view').getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.locator('.settings-view').waitFor({ state: 'hidden' })
  assert.equal(await page.evaluate(() => localStorage.getItem('score-trans-locale')), null)
  await settings.click()
  await page.locator('.sv-category-button', { hasText: '界面与外观' }).click()
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await choose('English')
  await preview('en-US', 3)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.getByRole('button', { name: 'Save changes', exact: true }).click()
  await page.waitForFunction(() => localStorage.getItem('score-trans-locale') === 'en-US')
  await preview('en-US', 3)
  await page.getByRole('radiogroup', { name: 'Display language' }).evaluate(group => {
    const [chinese, english] = group.querySelectorAll('button')
    chinese.click()
    queueMicrotask(() => {
      english.click()
      queueMicrotask(() => chinese.click())
    })
  })
  await page.locator('.settings-view[lang="zh-CN"]').waitFor()
  await page.waitForFunction(() => !document.documentElement.matches(':active-view-transition'))
  assert.equal(await page.evaluate(() => localStorage.getItem('score-trans-locale')), 'en-US')
  assert.deepEqual(errors, [])
})

test('设置页在窄窗口仍可离线查阅 AGPL、署名及第三方声明', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 800, height: 700 })
  await page.evaluate(() => { window.api.openExternal = async url => { window.sourceUrl = url } })
  await page.getByRole('button', { name: '设置', exact: true }).click()
  await page.getByRole('button', { name: '关于与许可' }).click()
  const dialog = page.getByRole('dialog', { name: /Score Trans/ })
  await dialog.waitFor()
  for (const [index, text] of ['Queen405', 'GNU AFFERO GENERAL PUBLIC LICENSE', 'PyMuPDF'].entries()) {
    const section = dialog.locator('details').nth(index)
    await section.locator('summary').click()
    assert.ok((await section.locator('pre').innerText()).includes(text))
  }
  await dialog.getByRole('button', { name: /查看源码/ }).click()
  assert.equal(await page.evaluate(() => window.sourceUrl), 'https://github.com/Queen405/score_trans/tree/v1.0.0')
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  assert.deepEqual(errors, [])
})

test('长谱只绘制视口附近的高亮，跨页滚动和切换视图保持文本位置', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1320, height: 820 })
  await button('新建简谱').click()
  const editor = workspace.locator('.editor-shell textarea')
  const lines = workspace.locator('.editor-highlight-line')
  const text = 'title=🎵\n1=C 4/4\n' + Array.from({ length: 256 }, (_, i) => '1 2 3 4 | // ' + i).join('\n')
  await editor.fill(text)
  await lines.first().waitFor()
  assert.ok(await lines.count() < 100)
  await editor.evaluate(el => { el.scrollTop = el.scrollHeight })
  await lines.filter({ hasText: '// 255' }).waitFor()
  const bottom = await editor.evaluate(el => el.scrollTop)
  assert.ok(bottom > 0)
  await page.getByRole('button', { name: '语法', exact: true }).click()
  await page.waitForFunction(() => !document.querySelector('.editor-highlight-line'))
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await lines.filter({ hasText: '// 255' }).waitFor()
  assert.equal(await editor.inputValue(), text)
  assert.equal(await editor.evaluate(el => el.scrollTop), bottom)
  await editor.evaluate(el => { el.scrollTop = 0 })
  await lines.filter({ hasText: 'title=🎵' }).waitFor()
  assert.deepEqual(errors, [])
})

test('识别区只保留邻近缩略图，滚动和隐藏卡片后仍可查看所有源页', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1200, height: 760 })
  const tab = name => page.getByRole('button', { name, exact: true }).click()
  await tab('识别')
  const buffer = await readFile(join(root, 'desktop/src/renderer/src/assets/icon.png'))
  const cards = page.locator('.upload-card')
  await page.locator('.recognize-view input[type=file]').first().setInputFiles(
    Array.from({ length: 20 }, (_, i) => ({ name: i + '.png', mimeType: 'image/png', buffer })),
  )
  await cards.nth(19).waitFor({ timeout: 30_000 })
  await cards.first().locator('img').waitFor()
  assert.ok(await cards.locator('img').count() < 20)
  await cards.last().scrollIntoViewIfNeeded()
  await cards.last().locator('img').waitFor()
  await cards.first().locator('img').waitFor({ state: 'detached' })
  await cards.last().locator('.upload-del').click()
  await page.getByRole('button', { name: '显示全部', exact: true }).click()
  assert.equal(await cards.count(), 20)
  await tab('工作台')
  await page.waitForFunction(() => !document.querySelector('.upload-card img'))
  await tab('识别')
  await cards.first().scrollIntoViewIfNeeded()
  await cards.first().locator('img').waitFor()
  assert.deepEqual(errors, [])
})

test('渲染诊断沿用悬浮范围，警告黄框和错误红框依次闪烁三次后消失', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors } = await openWorkspace(t, { width: 1520, height: 990 })
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await button('新建简谱').click()
  await workspace.locator('.editor-shell textarea').fill('1=C\n4/4\n1 2 3 | 5 6 7 1 | 1 BAD 3 4 | 1 2 3 4 |')
  await button('渲染').click()
  if (!await page.locator('.log-drawer.open').count()) await page.locator('.log-toggle').click()
  const target = severity => page.locator('.syntax-diagnostic.' + severity + ' .syntax-diagnostic-target').first()
  await target('warning').waitFor()
  await target('error').waitFor()
  const frame = workspace.locator('.measure-diagnostic-highlight')
  for (const [severity, index, color] of [['warning', 0, '234, 179, 8'], ['error', 2, '220, 38, 38']]) {
    await workspace.locator('.measure-hot-zone').nth(index).hover()
    const hover = workspace.locator('.measure-hover')
    await hover.waitFor()
    const bounds = await hover.boundingBox()
    await target(severity).click()
    await workspace.locator('.measure-diagnostic-highlight.' + severity).waitFor()
    assert.equal(await frame.count(), 1)
    assert.deepEqual(await frame.boundingBox(), bounds)
    const style = await frame.evaluate(el => {
      const css = getComputedStyle(el)
      return [css.borderColor, css.backgroundColor, css.animationIterationCount, css.pointerEvents]
    })
    assert.deepEqual(style, ['rgba(' + color + ', 0.75)', 'rgba(' + color + ', 0.1)', '3', 'none'])
  }
  await frame.waitFor({ state: 'detached', timeout: 4000 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await target('warning').click()
  await frame.waitFor()
  assert.equal(await frame.evaluate(el => getComputedStyle(el).animationName), 'none')
  await frame.waitFor({ state: 'detached', timeout: 4000 })
  assert.deepEqual(errors, [])
})

test('大型总谱自动缩放后保留全部声部并可保存重开', { timeout: 60_000 }, t => checkLargeScore(t, false))
test('大型总谱预览超高仍能保存、重开并编辑识别结果', { timeout: 60_000 }, t => checkLargeScore(t, true))

async function checkLargeScore(t, failPreview) {
  const { page, workspace, button, baseURL, errors } = await openWorkspace(
    t, { width: 1550, height: 960 }, undefined, failPreview,
  )
  const ids = Array.from({ length: 30 }, (_, i) => 'P' + (i + 1))
  const parts = ids.map(id => '<score-part id="' + id + '"><part-name>' + id + '</part-name></score-part>')
  const notes = ids.map(id => '<part id="' + id + '"><measure number="1"><attributes><divisions>1</divisions>' +
    '<time><beats>4</beats><beat-type>4</beat-type></time></attributes><note><pitch><step>C</step><octave>4</octave></pitch>' +
    '<duration>4</duration><type>whole</type></note></measure></part>')
  const xml = '<score-partwise version="4.0"><part-list>' + parts.join('') + '</part-list>' + notes.join('') + '</score-partwise>'
  await page.getByRole('button', { name: '识别', exact: true }).click()
  await page.locator('.recognize-view input[type=file]').first().setInputFiles({
    name: 'large.musicxml', mimeType: 'application/xml', buffer: Buffer.from(xml),
  })
  await page.locator('.upload-card').waitFor()
  const saved = () => page.waitForResponse(r => r.url().endsWith('/save-all') && r.request().method() === 'PATCH')
  const firstSave = saved()
  await page.getByRole('button', { name: '识别并自动填充', exact: true }).click()
  const batch = await (await firstSave).json()
  const source = batch.pages[0]
  assert.equal(source.status, 'completed')
  assert.ok(source.musicxml_file_id)
  assert.equal(source.jianpu_text.match(/@part /g).length, ids.length)
  assert.equal(batch.render_output_stale, true)
  assert.deepEqual(batch.render_page_file_ids, [])
  if (failPreview) {
    assert.equal(source.svg_file_id, '')
    assert.ok(source.error_message.some(item => item.key === 'warning.previewHeight'))
    await page.locator('.n-message').filter({ hasText: '识别完成，当前排版无法容纳全部声部，请调整排版' }).waitFor()
  } else {
    assert.ok(source.svg_file_id)
    const svg = await page.request.get(baseURL + '/files/' + source.svg_file_id, {
      headers: { Authorization: 'Bearer ' + token },
    })
    assert.ok(svg.ok())
    const body = await svg.text()
    assert.match(body, /reduced-score/)
    assert.equal(body.match(/class="note"/g)?.length, ids.length)
  }
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (!failPreview) {
    await button('渲染').click()
    await workspace.locator('.svg-inline .publication-content').first().waitFor()
  }
  await button('谱面排版').click()
  if (failPreview) {
    const layout = page.locator('.batch-layout-content')
    await layout.locator('.batch-layout-empty').waitFor()
    assert.ok(await page.locator('.batch-layout-actions button').last().isDisabled())
  } else {
    await page.locator('.batch-layout-status').filter({ hasText: '请检查打印字号' }).waitFor()
  }
  await page.locator('.batch-layout-actions button').first().click()
  if (!failPreview) await button('源码').click()
  const editor = workspace.locator('.editor-shell textarea')
  await editor.fill('title=保存测试\n' + await editor.inputValue())
  const edited = saved()
  await button('保存').click()
  assert.ok((await edited).ok())
  const response = await page.request.get(baseURL + '/history/' + batch.id, { headers: { Authorization: 'Bearer ' + token } })
  const restored = (await response.json()).pages[0]
  assert.equal(restored.original_musicxml, xml)
  assert.equal(restored.working_musicxml, xml)
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  await page.waitForFunction(() => document.querySelector('.editor-shell textarea')?.value.includes('保存测试'))
  assert.ok(await editor.isEditable())
  assert.deepEqual(errors, [])
}

test('整体缩放以原版面为 100%，保存后单独调整批次不改基础字号和全局设置', { timeout: 60_000 }, async t => {
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1580, height: 1020 })
  const settings = page.locator('.settings-view')
  await page.getByRole('button', { name: '设置', exact: true }).click()
  await settings.locator('.sv-category-button', { hasText: '简谱版式' }).click()
  const scale = settings.getByRole('spinbutton', { name: '谱面整体缩放', exact: true })
  assert.equal(await scale.inputValue(), '100')
  assert.equal(await scale.getAttribute('aria-valuemin'), '25')
  assert.equal(await scale.getAttribute('aria-valuemax'), '150')
  const size = settings.getByRole('spinbutton', { name: '数字音符字号', exact: true })
  const original = await size.inputValue()
  await scale.fill('80')
  await scale.press('Enter')
  assert.equal(await size.inputValue(), original)
  const saved = page.waitForResponse(r => r.url().endsWith('/settings') && r.request().method() === 'PUT')
  await settings.getByRole('button', { name: '保存更改', exact: true }).click()
  assert.equal((await (await saved).json()).jianpu_content_scale_percent, 80)
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  await button('新建简谱').click()
  await workspace.locator('.editor-shell textarea').fill('1=C 4/4\n1 2 3 4 | 5 6 7 1 |')
  await button('渲染').click()
  const paper = workspace.locator('.svg-inline .publication-content').first()
  await paper.waitFor()
  assert.equal(await paper.getAttribute('transform'), 'scale(0.704)')
  await button('谱面排版').click()
  const modal = page.locator('.batch-layout-modal')
  const input = label => modal.locator('.sv-form-row', { hasText: label }).locator('input').first()
  const gap = await input('声部间距').inputValue()
  await input('谱面整体缩放').fill('50')
  await input('谱面整体缩放').press('Enter')
  await modal.locator('.publication-content[transform="scale(0.44)"]').waitFor()
  assert.equal(await input('数字音符字号').inputValue(), original)
  assert.equal(await input('声部间距').inputValue(), gap)
  await modal.getByRole('button', { name: '应用', exact: true }).click()
  await modal.waitFor({ state: 'hidden' })
  await workspace.locator('.svg-inline .publication-content[transform="scale(0.44)"]').waitFor()
  const response = await page.request.get(baseURL + '/settings', { headers: { Authorization: 'Bearer ' + token } })
  assert.equal((await response.json()).jianpu_content_scale_percent, 80)
  assert.deepEqual(errors, [])
})

test('渲染页码可直接跳页，左右页数和选中页相互独立', { timeout: 60_000 }, async t => {
  const { page, workspace, button, baseURL, errors } = await openWorkspace(t, { width: 1200, height: 800 })
  const pages = [1, 2].map(n => ({
    input_file_name: 'source-' + n + '.png',
    jianpu_text: '1=C 4/4\n' + 'q1 q2 q3 q4 q5 q6 q7 q1 | '.repeat(150),
  }))
  const saved = await page.request.post(baseURL + '/history', {
    headers: { Authorization: 'Bearer ' + token },
    data: { pages, jianpu_text: pages.map((p, i) => `// @page ${i + 1}\n${p.jianpu_text}`).join('\n') },
  })
  assert.ok(saved.ok())
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  const source = workspace.getByRole('textbox', { name: '原谱页码' })
  await source.waitFor()
  const rendered = page.waitForResponse(r => r.url().endsWith('/render/batch-a4') && r.request().method() === 'POST')
  await button('渲染').click()
  const count = (await (await rendered).json()).pages.length
  assert.ok(count > 2)
  const nav = workspace.locator('.render-page-nav')
  const field = nav.getByRole('textbox', { name: '渲染页码' })
  await field.waitFor()
  assert.equal(await field.inputValue(), '1')
  assert.equal(await nav.locator('.page-total').innerText(), '/ ' + count)
  assert.ok(await nav.getByRole('button', { name: '上一页' }).isDisabled())
  await field.fill(String(count))
  await field.press('Enter')
  await page.waitForFunction(() => Number(document.querySelector('.workspace .svg-inline svg')?.getAttribute('data-playback-start-tick')) > 0)
  assert.equal(await field.inputValue(), String(count))
  assert.ok(await nav.getByRole('button', { name: '下一页' }).isDisabled())
  assert.equal(await source.inputValue(), '1')
  await field.fill(String(count + 1))
  await field.press('Enter')
  assert.equal(await field.getAttribute('aria-invalid'), 'true')
  await field.press('Escape')
  assert.equal(await field.inputValue(), String(count))
  await field.fill('１')
  await field.press('Enter')
  await page.waitForFunction(() => document.querySelector('.render-page-nav input').value === '1')
  await field.press('ArrowDown')
  await page.waitForFunction(() => document.querySelector('.render-page-nav input').value === '2')
  await nav.getByRole('button', { name: '上一页' }).click()
  await page.waitForFunction(() => document.querySelector('.render-page-nav input').value === '1')
  assert.equal(await source.inputValue(), '1')
  assert.deepEqual(errors, [])
})

test('五线谱 AI 校对逐节显示差异，写回并保留其余建议', { timeout: 60000 }, async t => {
  let inspect
  const model = createServer(async (req, res) => {
    const chunks = []
    for await (const chunk of req) chunks.push(chunk)
    await inspect(JSON.parse(Buffer.concat(chunks)), res)
  })
  model.listen(0, '127.0.0.1')
  await once(model, 'listening')
  t.after(() => model.close())
  const { page, workspace, button, errors, baseURL } = await openWorkspace(t, { width: 1300, height: 800 },
    'http://127.0.0.1:' + model.address().port)
  const headers = { Authorization: 'Bearer ' + token }
  const body = '1=C 4/4\n1 2 3 4 |\n1 2 3 4 |\n1 2 3 4 |'
  const score = '// @page 1\n' + body + '\n// @page 2\n1=C 4/4\n5 6 7 1 |'
  const elements = [1, 2, 3].map((n, i) => ({
    source_id: 'n' + n, measure: { part_id: 'P1', number: String(n) },
    bounds: { x: 20 + i * 100, y: 35, width: 60, height: 40 }, hit_path: '',
  }))
  elements[0].hit_path = 'M28 39h10v10h-10Z'
  elements[0].shape = 'NOTEHEAD_BLACK'
  const inspections = [{ source_id: 'beam', shape: 'beam', hit_path: 'M26 65h40v7h-40Z M30 48h4v17h-4Z' }]
  const text_anchors = elements.map(({ source_id }, i) => ({
    source_id, role: 'note', start_utf16: 8 + 10 * i, end_utf16: 9 + 10 * i,
  }))
  const other = await page.request.post(baseURL + '/history', {
    headers, data: { jianpu_text: '// @page 1\n' + body, pages: [{
      input_file_name: 'other.png', input_file_id: '111111111111', jianpu_text: body,
    }] },
  })
  assert.ok(other.ok(), await other.text())
  const saved = await page.request.post(baseURL + '/history', {
    headers, data: { jianpu_text: score, pages: [{
      input_file_name: 'review.png', input_file_id: '111111111111', jianpu_text: body,
      source_map_file_id: '222222222222', overlay_file_id: '333333333333',
      musicxml_file_id: '444444444444', text_anchors,
    }, {
      input_file_name: 'sibling.png', input_file_id: '111111111111', jianpu_text: '1=C 4/4\n5 6 7 1 |',
    }] },
  })
  assert.ok(saved.ok(), await saved.text())
  const reviewRequests = []
  page.on('request', req => { if (req.url().endsWith('/reviews')) reviewRequests.push(req.url()) })
  const png = await page.evaluate(() => {
    const canvas = document.createElement('canvas')
    canvas.width = 300
    canvas.height = 140
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = 'white'
    ctx.fillRect(0, 0, 300, 140)
    ctx.fillStyle = 'black'
    for (let i = 0; i < 5; i++) ctx.fillRect(0, 35 + i * 10, 300, 1)
    for (let i = 0; i < 3; i++) ctx.fillRect(50 + i * 100, 51, 8, 6)
    return canvas.toDataURL().split(',')[1]
  })
  await page.route("**/files/exists", route => route.fulfill({ json: { files: Object.fromEntries([1, 2, 3, 4].map(i => [String(i).repeat(12), true])) } }))
  await page.route('**/files/111111111111', route => route.fulfill({ contentType: 'image/png', body: Buffer.from(png, 'base64') }))
  await page.route('**/files/222222222222', route => route.fulfill({ json: { version: 3, recognizer: 'copista', sheets: [{ width: 300, height: 140, elements, inspections }] } }))
  await page.route('**/files/333333333333', route => route.fulfill({
    contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="140"><path stroke="red" d="M0 50H300"/></svg>',
  }))
  const seen = []
  let advance
  const firstGate = new Promise(resolve => { advance = resolve })
  let release
  const gate = new Promise(resolve => { release = resolve })
  inspect = async (req, res) => {
    seen.push(req.number)
    assert.equal(req.document, score)
    assert.ok(!('overlay_png' in req))
    assert.equal(req.heads.length, req.number === '1' ? 1 : 0)
    const bytes = Buffer.from(req.original_png.split(',')[1], 'base64')
    assert.equal(bytes.readUInt32BE(16), req.number === '1' ? 104 : 88)
    assert.equal(bytes.readUInt32BE(20), req.number === '1' ? 140 : 139)
    if (req.number === '1') await firstGate
    if (req.number === '2') await gate
    res.end(JSON.stringify([{ original_text: '1 2 3 4', start: req.offsets[0], status: 'suggestion', result: req.number === '1' ? '#1 2 5 4' : '1 3 4 5' }]))
  }
  await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  const measure = n => workspace.locator(`[data-measure-key="P1:${n}"]`)
  await measure(1).waitFor()
  if (!await workspace.locator('.svg-overlay-img').count()) await button('叠加').click()
  const note = workspace.locator('[data-source-id="n1"]').first()
  await note.waitFor()
  const over = async (x, y) => {
    const point = await measure(1).evaluate((el, [x, y]) => {
      const p = new DOMPoint(x, y).matrixTransform(el.getScreenCTM())
      return { x: p.x, y: p.y }
    }, [x, y])
    await page.mouse.move(point.x, point.y)
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => resolve())))
    return measure(1).evaluate(el => getComputedStyle(el).stroke)
  }
  const blank = await over(60, 37)
  assert.notEqual(blank, 'rgba(0, 0, 0, 0)')
  assert.equal(await over(45, 68), blank)
  assert.equal(await over(32, 58), blank)
  assert.notEqual(await over(33, 44), blank)
  assert.ok(await note.evaluate(el => el.matches(':hover')))
  assert.equal(await over(32, 58), blank)
  assert.notEqual(await over(150, 50), blank)
  const selected = workspace.locator('.measure-review-hit.selected')
  await measure(2).click()
  await measure(1).click({ modifiers: ['Control'] })
  assert.equal(await selected.count(), 2)
  await over(100, 110)
  await page.mouse.down()
  await page.mouse.up()
  assert.equal(await selected.count(), 0)
  assert.ok(await button('AI 校对').isDisabled())
  await measure(2).click()
  await workspace.locator('.editor-textarea').click()
  assert.equal(await selected.count(), 0)
  await measure(2).click()
  await measure(1).click({ modifiers: ['Control'] })
  assert.deepEqual(seen, [])
  await button('AI 校对').click()
  await workspace.locator('[data-measure-key="P1:1"].reviewing').waitFor()
  const batchDot = workspace.locator('.hist-batch-head').filter({ hasText: 'review.png' }).locator('.hist-dot')
  const pageDots = workspace.locator('.hist-page-item .hist-dot')
  const pageDot = pageDots.first()
  const dotFill = (dot = batchDot) => dot.evaluate(el => getComputedStyle(el).backgroundImage)
  assert.match(await dotFill(pageDot), /conic-gradient/)
  assert.equal(await dotFill(pageDots.nth(1)), 'none')
  assert.match(await dotFill(), /conic-gradient/)
  assert.equal(await workspace.locator('.review-progress').count(), 0)
  const queued = workspace.locator('.measure-review-hit.queued')
  assert.deepEqual(await queued.evaluateAll(els => els.map(el => el.dataset.measureKey)), ['P1:2'])
  await measure(2).hover()
  const dash = await queued.evaluate(el => {
    const style = getComputedStyle(el)
    return [style.stroke, style.strokeDasharray, style.animationName]
  })
  assert.notEqual(dash[0], blank)
  assert.notEqual(dash[1], 'none')
  assert.notEqual(dash[2], 'none')
  const switchTo = async name => {
    await workspace.locator('.hist-batch-head').filter({ hasText: name }).click()
    await workspace.locator('.hist-page-item').filter({ hasText: name }).click()
  }
  const inputs = workspace.locator('.review-input')
  await inputs.nth(3).fill('7 1 |')
  assert.equal(await inputs.nth(3).inputValue(), '1 2 3 4 |')
  await inputs.nth(4).press('Home')
  await inputs.nth(4).press('ArrowRight')
  await inputs.nth(4).press('Backspace')
  const liveEdit = page.waitForRequest(r => r.url().endsWith('/render/jianpu-live-svg')
    && r.postDataJSON().jianpu_text.includes('7 2 3 4 |'))
  await inputs.nth(4).press('7')
  const renderedEdit = await liveEdit
  assert.ok(renderedEdit.postDataJSON().cursor_offset > score.lastIndexOf('1 2 3 4'))
  assert.ok((await renderedEdit.response()).ok())
  assert.equal(await inputs.nth(4).inputValue(), '7 2 3 4 |')
  await workspace.locator('.live-svg svg').waitFor()
  await inputs.nth(4).press('Home')
  await inputs.nth(4).press('Delete')
  await inputs.nth(4).press('1')
  await switchTo('other.png')
  await workspace.locator('.editor-textarea').waitFor()
  assert.equal(await workspace.locator('.review-source').count(), 0)
  assert.equal(await dotFill(pageDot), 'none')
  advance()
  await page.waitForFunction(() => Object.keys(localStorage).some(key =>
    key.startsWith('score-trans:pending-review:') && JSON.parse(localStorage.getItem(key)).rows.length
  ))
  assert.match(await dotFill(), /conic-gradient/)
  assert.equal(await workspace.locator('.review-progress').count(), 0)
  await switchTo('review.png')
  await workspace.locator('[data-measure-key="P1:2"].reviewing').waitFor()
  assert.equal(await measure(1).evaluate(el => getComputedStyle(el).stroke), 'rgba(0, 0, 0, 0)')
  assert.equal(await queued.count(), 0)
  assert.equal(await measure(2).evaluate(el => getComputedStyle(el).strokeDasharray), 'none')
  assert.equal(await workspace.locator('.editor-textarea').evaluate(el => el.readOnly), true)
  assert.equal(await workspace.locator('.editor-mode-button').first().isDisabled(), true)
  assert.equal(await button('接受').count(), 1)
  assert.equal(await button('拒绝').count(), 1)
  const review = workspace.locator('.review-source')
  const target = review.locator('.review-target')
  assert.equal(await target.textContent(), '1 2 3 4')
  const lines = review.locator('.editor-highlight-line')
  assert.equal(await lines.evaluateAll(rows => {
    const index = rows.findIndex(row => row.querySelector('.review-target'))
    return rows[index - 1]?.classList.contains('proposed')
  }), true)
  assert.equal(await review.locator('.original').textContent(), '1 2 3 4 |')
  assert.equal(await review.locator('.proposed > span').first().textContent(), '#1 2 5 4 |')
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (await button('历史记录').getAttribute('aria-expanded') === 'false') await button('历史记录').click()
  await switchTo('review.png')
  await workspace.locator('[data-measure-key="P1:2"].reviewing').waitFor()
  assert.match(await dotFill(pageDot), /conic-gradient/)
  assert.equal(await dotFill(pageDots.nth(1)), 'none')
  assert.deepEqual(seen, ['1', '2'])
  const labels = await review.locator('.editor-gutter-line').allTextContents()
  assert.deepEqual(labels.slice(2, 6), ['1', '', '2', '3'])
  await button('接受').click()
  assert.equal(await button('接受').count(), 0)
  assert.equal(await target.textContent(), '1 2 3 4')
  release()
  await workspace.locator('.reviewing').first().waitFor({ state: 'detached' })
  assert.deepEqual(seen, ['1', '2'])
  assert.equal(await dotFill(), 'none')
  assert.equal(await dotFill(pageDot), 'none')
  assert.equal(await selected.count(), 0)
  assert.equal(await target.count(), 0)
  await button('拒绝').waitFor()
  const save = page.waitForResponse(r => r.url().includes('/save-all'))
  await button('保存').click()
  assert.ok((await save).ok())
  await button('渲染').click()
  await workspace.locator('.editor-mode-button.active').filter({ hasText: '渲染' }).waitFor()
  await workspace.locator('.svg-inline .publication-content').first().waitFor()
  await switchTo('other.png')
  await workspace.locator('.editor-textarea').waitFor()
  assert.equal(await button('拒绝').count(), 0)
  await switchTo('review.png')
  await button('拒绝').waitFor()
  assert.equal(await button('源码').getAttribute('aria-pressed'), 'true')
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (await button('历史记录').getAttribute('aria-expanded') === 'false') await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  await button('拒绝').waitFor()
  assert.equal(await review.locator('.proposed').count(), 1)
  assert.equal(await review.locator('.proposed > span').first().textContent(), '1 3 4 5 |')
  assert.deepEqual(seen, ['1', '2'])
  await button('拒绝').click()
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (await button('历史记录').getAttribute('aria-expanded') === 'false') await button('历史记录').click()
  await workspace.locator('.hist-batch-head').first().click()
  await workspace.locator('.hist-page-item').first().click()
  await workspace.locator('.editor-textarea').waitFor()
  assert.equal(await button('拒绝').count(), 0)
  assert.equal(await workspace.locator('.editor-textarea').inputValue(), score.replace('1 2 3', '#1 2 5'))
  assert.deepEqual(reviewRequests, [])
  inspect = (req, res) => {
    seen.push(req.number)
    res.writeHead(503).end()
  }
  await measure(3).click()
  await measure(2).click({ modifiers: ['Control'] })
  await button('AI 校对').click()
  await page.getByText(/校对失败.*P1:2/).first().waitFor()
  assert.equal(await queued.count(), 0)
  assert.deepEqual(seen, ['1', '2', '2'])
  await page.locator('.log-line.error').filter({ hasText: /AI 校对失败.*P1:2/ }).waitFor({ state: 'attached' })
  assert.equal(await target.count(), 0)
  const tab = name => page.getByRole('button', { name, exact: true }).first().click()
  const setReview = async enabled => {
    await tab('设置')
    await page.locator('.sv-category-button', { hasText: '转换与导出' }).click()
    const settings = page.locator('.settings-view')
    await settings.locator('[data-field=aiReviewEnabled] .n-switch').click()
    const thinking = settings.locator('[data-field=aiReviewThinking] .n-switch')
    assert.equal(await thinking.getAttribute('aria-checked'), 'true')
    const effort = settings.locator('[data-field=aiReviewThinking]').getByRole('radio')
    const toggleBox = await thinking.locator('.n-switch__rail').boundingBox()
    const enabledBox = await settings.locator('[data-field=aiReviewEnabled] .n-switch__rail').boundingBox()
    assert.equal(toggleBox.x, enabledBox.x)
    const choiceBox = await effort.first().boundingBox()
    assert.ok(choiceBox.x > toggleBox.x + toggleBox.width)
    assert.ok(Math.abs(choiceBox.y + choiceBox.height / 2 - toggleBox.y - toggleBox.height / 2) < 2)
    assert.deepEqual(await effort.allInnerTexts(), ['low', 'high', 'max'])
    assert.equal(await effort.nth(1).getAttribute('aria-checked'), 'true')
    assert.equal(await effort.last().isEnabled(), enabled)
    if (enabled) {
      await effort.last().click()
      await thinking.click()
      assert.equal(await effort.last().isEnabled(), false)
    }
    const parallel = settings.locator('[data-field=aiReviewConcurrency]').getByRole('radio')
    assert.deepEqual(await parallel.allInnerTexts(), ['1', '2', '3', '4'])
    assert.equal(await parallel.first().isEnabled(), enabled)
    if (enabled) await parallel.nth(1).click()
    const saved = page.waitForResponse(r => r.url().endsWith('/settings') && r.request().method() === 'PUT')
    await settings.getByRole('button', { name: '保存更改', exact: true }).click()
    const data = await (await saved).json()
    assert.equal(data.ai_review_thinking, !enabled)
    assert.equal(data.ai_review_effort, enabled ? 'max' : 'high')
    assert.equal(data.ai_review_enabled, enabled)
    if (enabled) assert.equal(data.ai_review_concurrency, 2)
    await tab('工作台')
  }
  await setReview(false)
  assert.equal(await button('AI 校对').count(), 0)
  assert.equal(await workspace.locator('.measure-review-hit').count(), 0)
  await note.waitFor()
  await setReview(true)
  const pending = new Map()
  const both = Promise.withResolvers()
  const third = Promise.withResolvers()
  inspect = (req, res) => {
    assert.equal(req.thinking, false)
    assert.equal(req.effort, 'max')
    pending.set(req.number, (result, status = 'suggestion') => res.end(JSON.stringify([{
      start: req.offsets[0], original_text: req.document.slice(req.offsets[0]).split(' |')[0], status, result: result ?? req.document.slice(req.offsets[0]).split(' |')[0],
    }])))
    if (pending.size === 2) both.resolve()
    if (req.number === '3') third.resolve()
  }
  await measure(3).click()
  await measure(1).click({ modifiers: ['Control'] })
  await measure(2).click({ modifiers: ['Control'] })
  await button('AI 校对').click()
  await both.promise
  assert.deepEqual([...pending.keys()].sort(), ['1', '2'])
  await workspace.locator('.measure-review-hit.reviewing').nth(1).waitFor()
  assert.equal(await workspace.locator('.measure-review-hit.reviewing').count(), 2)
  assert.equal(await target.count(), 2)
  assert.equal(await queued.count(), 1)
  await pending.get('2')('2 2 3 4')
  await third.promise
  await button('接受').click()
  await pending.get('3')(null, 'clean')
  await pending.get('1')(null, 'clean')
  await workspace.locator('.reviewing').first().waitFor({ state: 'detached' })
  assert.equal(await queued.count(), 0)
  assert.ok((await workspace.locator('.editor-textarea').inputValue()).includes('2 2 3 4 |'))
  const cleanLogs = page.locator('.log-line.info').filter({ hasText: /AI 校对完成.*未发现问题/ })
  assert.equal(await cleanLogs.count(), 2)
  for (const key of ['P1:1', 'P1:3']) assert.equal(await cleanLogs.filter({ hasText: key }).count(), 1)
  // Simulate an expired task after backend restart, with one finished suggestion.
  const saveCurrent = page.waitForResponse(r => r.url().includes('/save-all'))
  await button('保存').click()
  const batch = await (await saveCurrent).json()
  const text = await workspace.locator('.editor-textarea').inputValue()
  await page.evaluate(({ batch, text }) => {
    const start = text.lastIndexOf('1 2 3 4')
    localStorage.setItem('score-trans:review-queue:' + batch.id, JSON.stringify({
      id: crypto.randomUUID(), page: String(batch.pages[0].id), text,
      pending: [{ key: 'P1:3', offsets: [start], originalOffsets: [start], taskId: 'deadbeef0000' }],
    }))
    localStorage.setItem('score-trans:pending-review:' + batch.id, JSON.stringify({
      text, rows: [{ start: text.indexOf('2 2 3 4'), original_text: '2 2 3 4', result: '4 2 3 4' }],
    }))
  }, { batch, text })
  const resumed = []
  inspect = (req, res) => {
    resumed.push(req.number)
    res.end(JSON.stringify([{ start: req.offsets[0], original_text: '1 2 3 4', status: 'clean', result: '1 2 3 4' }]))
  }
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (await button('历史记录').getAttribute('aria-expanded') === 'false') await button('历史记录').click()
  await switchTo('review.png')
  await button('继续校对').click()
  await workspace.locator('.review-progress', { hasText: '1 处待确认' }).waitFor()
  assert.deepEqual(resumed, ['3'])
  assert.equal(await cleanLogs.count(), 1)
  assert.ok((await cleanLogs.textContent()).includes('批次 ' + batch.id + ' · P1:3'))
  await button('拒绝').click()

  // Six pages share the same source file. Only page two owns the review.
  const pages = Array.from({ length: 6 }, (_, index) => ({
    input_file_name: 'multi-' + (index + 1) + '.png', input_file_id: '111111111111',
    jianpu_text: body, source_map_file_id: '222222222222', overlay_file_id: '333333333333',
    musicxml_file_id: '444444444444', text_anchors,
  }))
  const multi = await page.request.post(baseURL + '/history', {
    headers, data: { pages, jianpu_text: pages.map((p, i) => '// @page ' + (i + 1) + '\n' + p.jianpu_text).join('\n') },
  })
  assert.ok(multi.ok(), await multi.text())
  const finish = Promise.withResolvers()
  inspect = async (req, res) => {
    await finish.promise
    res.end(JSON.stringify([{ start: req.offsets[0], original_text: '1 2 3 4', status: 'incomplete', result: '1 2 3 4' }]))
  }
  await page.reload()
  await page.getByRole('button', { name: '工作台', exact: true }).click()
  if (await button('历史记录').getAttribute('aria-expanded') === 'false') await button('历史记录').click()
  const multiHead = workspace.locator('.hist-batch-head').filter({ hasText: 'multi-1.png' })
  await multiHead.click()
  await workspace.locator('.hist-page-item').nth(1).click()
  await measure(1).click()
  await button('AI 校对').click()
  await workspace.locator('.measure-review-hit.reviewing').first().waitFor()
  const litPages = () => pageDots.evaluateAll(dots => dots.map(dot => getComputedStyle(dot).backgroundImage.includes('conic-gradient')))
  try {
    assert.match(await dotFill(multiHead.locator('.hist-dot')), /conic-gradient/)
    assert.deepEqual(await litPages(), [false, true, false, false, false, false])
    await multiHead.click()
    await multiHead.click()
    await pageDots.nth(5).waitFor()
    assert.deepEqual(await litPages(), [false, true, false, false, false, false])
  } finally {
    finish.resolve()
  }
  await workspace.locator('.measure-review-hit.reviewing').first().waitFor({ state: 'detached' })
  await workspace.locator('.review-attention', { hasText: '需复核 1 节' }).waitFor()
  await page.locator('.log-line.info').filter({ hasText: /P1:1.*模型未完成/ }).waitFor()
  assert.deepEqual(await litPages(), Array(6).fill(false))
  assert.deepEqual(errors, [])
})

test('OCR 密钥按服务商隔离，切换后保留草稿，保存后重新打开仍正确', { timeout: 60_000 }, async t => {
  const { page, errors } = await openWorkspace(t, { width: 1280, height: 850 })
  const settings = page.getByRole('button', { name: '设置', exact: true })
  await settings.click()
  const key = page.locator('.sv-key input').first()
  async function select(name) {
    await page.locator('.sv-provider-select').first().click()
    const response = page.waitForResponse(r => r.url().includes('ocr_provider='))
    await page.locator('.n-base-select-option').filter({ hasText: name }).first().click()
    assert.ok((await response).ok())
    await page.waitForFunction(() => document.querySelector('.sv-key input')?.disabled === false)
  }
  async function save() {
    const response = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith('/settings'))
    await page.locator('.sv-primary').click()
    assert.ok((await response).ok())
    await page.waitForFunction(() => !document.querySelector('.sv-provider-select')?.closest('[inert]'))
  }
  await select('DeepSeek')
  await key.fill('test-deepseek')
  await save()
  await select('硅基流动')
  assert.equal(await key.inputValue(), '')
  await key.fill('test-siliconflow')
  await select('DeepSeek')
  assert.equal(await key.inputValue(), 'test-deepseek')
  await select('硅基流动')
  assert.equal(await key.inputValue(), 'test-siliconflow')
  await save()
  await page.reload()
  await settings.click()
  await page.waitForFunction(() => document.querySelector('.sv-key input')?.value === 'test-siliconflow')
  await select('DeepSeek')
  assert.equal(await key.inputValue(), 'test-deepseek')
  assert.deepEqual(errors, [])
})

test('目录设置支持浏览、打开、恢复默认与区分旧库和迁移', { timeout: 60000 }, async t => {
  const { page, baseURL, errors } = await openWorkspace(t, { width: 1280, height: 880 })
  const response = await page.request.get(baseURL + '/settings', { headers: { Authorization: 'Bearer ' + token } })
  const current = await response.json()
  const dirs = { dataDir: current.data_dir, cacheDir: current.cache_dir, outputDir: join(tmpdir(), 'exports') }
  const output = join(tmpdir(), '我的导出')
  const old = join(tmpdir(), '旧版', 'data')
  const cache = join(tmpdir(), '旧版', 'cache')
  const next = join(tmpdir(), '迁移目标')
  await page.evaluate(({ dirs, output, old, cache, next }) => {
    const selected = [output, old, old, next]
    window.api.selectDirectory = async () => selected.shift()
    window.api.openFolder = async path => { window.opened = path }
    window.api.inspectStoragePath = async (field, path) => {
      if (!path) return { path: dirs[field], mode: 'active' }
      if (path === old) return { path, mode: 'existing', cacheDir: cache }
      return { path, mode: path === next ? 'copy' : 'active' }
    }
    window.api.setStoragePaths = async paths => {
      window.planned = paths
      return paths
    }
  }, { dirs, output, old, cache, next })
  await page.getByRole('button', { name: '设置', exact: true }).click()
  await page.locator('.sv-category-button', { hasText: '转换与导出' }).click()
  const row = field => page.locator('[data-field="' + field + '"]')
  const action = (field, name) => row(field).getByRole('button', { name }).click()
  const get = field => row(field).locator('input').inputValue()
  const confirm = async label => {
    const dialog = page.locator('.n-dialog')
    await dialog.getByRole('button', { name: label, exact: true }).click()
    await dialog.waitFor({ state: 'detached' })
  }
  for (const field of Object.keys(dirs)) {
    await row(field).scrollIntoViewIfNeeded()
    for (const name of ['浏览', '打开', '恢复默认目录']) {
      assert.ok(await row(field).getByRole('button', { name }).isVisible())
    }
  }
  await action('outputDir', '浏览')
  assert.equal(await get('outputDir'), output)
  await action('outputDir', '打开')
  assert.equal(await page.evaluate(() => window.opened), output)
  const save = page.waitForResponse(r => r.request().method() === 'PUT' && r.url().endsWith('/settings'))
  await page.locator('.sv-primary').click()
  assert.equal((await (await save).json()).output_dir, output)
  await action('outputDir', '恢复默认目录')
  assert.equal(await get('outputDir'), dirs.outputDir)
  await action('dataDir', '浏览')
  await confirm('取消')
  assert.equal(await get('dataDir'), dirs.dataDir)
  await action('dataDir', '浏览')
  await confirm('确认选择')
  assert.equal(await get('cacheDir'), cache)
  await action('cacheDir', '浏览')
  await page.getByText('迁移当前缓存', { exact: true }).waitFor()
  await confirm('确认选择')
  await page.locator('.sv-primary').click()
  await page.getByRole('button', { name: '稍后重启' }).click()
  assert.deepEqual(await page.evaluate(() => window.planned), { dataDir: old, cacheDir: next, useData: true })
  assert.deepEqual(errors, [])
})
