import assert from 'node:assert/strict'
import fs from 'node:fs'
import { createPinia } from 'pinia'
import test from 'node:test'
import ts from 'typescript'
import { i18nStubUrl, noticeUrl } from './lib/i18n-stub.mjs'

const { present, locale, t } = await import(i18nStubUrl)
const { notice, errorNotice, distinctMessages, technicalDetail, redactDetail } = await import(noticeUrl)
const root = new URL('../src/renderer/src/', import.meta.url)
const source = path => fs.readFileSync(new URL(path, root), 'utf8')
const program = ts.transpileModule(source('stores/log.ts'), {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText.replace("from 'pinia'", "from '" + import.meta.resolve('pinia') + "'")
  .replace("from 'vue'", "from '" + import.meta.resolve('vue') + "'")
const { useLogStore } = await import('data:text/javascript;base64,' + Buffer.from(program).toString('base64'))

test('existing log entries retranslate with their parameters and stable IDs', () => {
  const log = useLogStore(createPinia())
  const name = '乐谱-{count}.pdf'
  const failure = { key: 'issue.pdf', detail: 'Authorization: Bearer abcdef' }
  locale.value = 'zh-CN'
  log.addError(notice('issue.uploadFailed', { name, reason: failure }))
  const entry = log.entries[0]
  const before = [entry.id, entry.timestamp, log.errorCount]
  assert.match(present(entry.message), /PDF 页面转换失败/)
  locale.value = 'en-US'
  assert.equal(present(entry.message), 'Could not upload 乐谱-{count}.pdf. Could not convert PDF pages. Check that the file is intact.')
  assert.equal(technicalDetail(entry.message), 'Authorization: Bearer [redacted]')
  assert.deepEqual([entry.id, entry.timestamp, log.errorCount], before)
  log.addLog(notice('settings.view.saved'))
  locale.value = 'zh-CN'
  assert.equal(present(log.entries[1].message), '配置已保存')
  assert.ok(present(entry.message).includes(name))
  for (let i = 0; i < 1000; i++) log.addLog({ key: 'progress.start' })
  assert.equal(log.entries.length, 1000)
  assert.equal(log.errorCount, 0)
  log.$dispose()
})

test('language switch during recognition preserves the stage, page and technical original', () => {
  const stage = { key: 'progress.BINARY' }
  const line = notice('recognize.timeline.currentPageStage', { page: 2, stage })
  locale.value = 'zh-CN'
  assert.equal(present(line), '第 2 页 · 图像二值化')
  locale.value = 'en-US'
  assert.equal(present(line), 'Page 2 · Converting the image to black and white')
  assert.notEqual(present(stage), present({ key: 'progress.BINARY_done' }))
  assert.equal(present({ key: 'issue.original', params: { text: '旧消息' } }), 'Original history entry: 旧消息')
  assert.equal(present({ key: 'diagnostic.underfull', params: { actual: '25/8', target: '4' } }),
    'Underfull measure. Found 25/8 beats, expected 4.')
  assert.equal(t('app.log.errorsCount', { count: 1 }), '1 error')
  assert.equal(t('app.log.warningsCount', { count: 1 }), '1 warning')
  assert.equal(t('app.log.warningsCount', { count: 2 }), '2 warnings')
})

test('duplicate warnings from task JSON and batch conversion collapse without losing details', () => {
  const a = { key: 'warning.slurs', params: { starts: 1, ends: 0 } }
  const b = { key: 'warning.slurs', params: { ends: 0, starts: 1 }, detail: null }
  assert.deepEqual(distinctMessages([a, b, { ...b, detail: 'other' }]), [b, { ...b, detail: 'other' }])
  const failure = errorNotice(new Error('api_key=not-for-display&token=hidden'))
  assert.equal(failure.key, 'issue.operation')
  assert.equal(failure.detail, 'api_key=[redacted]&token=[redacted]')
  assert.equal(redactDetail(failure.detail), failure.detail)
  assert.doesNotMatch(present(failure), /api_key/)
})

test('quoted credentials and complete cookie headers are redacted before logging', () => {
  const detail = 'Cookie: id=first; session=second\n' + JSON.stringify({ password: 'a b"c d', apiKey: 'e f' })
  const message = errorNotice({ localized: { key: 'issue.operation', detail } })
  assert.equal(message.detail, 'Cookie: [redacted]\n{"password":[redacted],"apiKey":[redacted]}')
  assert.equal(technicalDetail(message), message.detail)
})

test('both catalogs cover the desktop log keys and server messages', () => {
  const catalog = JSON.parse(source('i18n/messages.json'))
  for (const [key, [zh, en]] of Object.entries(catalog)) {
    assert.ok(zh && en && !/\p{Script=Han}/u.test(en), key)
    const placeholders = text => [...text.matchAll(/\{([a-zA-Z]\w*)\}/g)].map(m => m[1]).sort()
    // Chinese names of instrument marks are omitted in English, which uses the exact token.
    assert.deepEqual(placeholders(zh).filter(k => k !== 'label'), placeholders(en), key)
  }
  for (const file of fs.readdirSync(root, { recursive: true }).filter(f => f.endsWith('.vue'))) {
    const text = source(file)
    assert.doesNotMatch(text, /\b(?:log|logStore)\.add(?:Log|Error)\(\s*t\(/, file)
    for (const [, key] of text.matchAll(/\bnotice\('([\w.]+)'/g)) {
      for (const lang of ['zh-CN', 'en-US']) {
        locale.value = lang
        assert.notEqual(t(key), key, file + ' ' + key)
      }
    }
  }
})

test('AI duration warnings keep page, part and measure when the user switches language', () => {
  const warning = { key: 'diagnostic.underfull', params: {
    sourcePage: 2, partNumber: 3, measureNumber: 4, actual: '3', target: '4',
  } }
  locale.value = 'zh-CN'
  assert.match(present(warning), /第 2 页.*第 3 分谱.*4.*少拍/)
  locale.value = 'en-US'
  assert.match(present(warning), /Page 2.*Part 3.*4.*Underfull/)
})
