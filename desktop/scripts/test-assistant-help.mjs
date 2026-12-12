import assert from 'node:assert/strict'
import test from 'node:test'
import { reactive } from 'vue'
import { createLoader } from './lib/load-source.mjs'

function draftFor(issues, status = 'failed') {
  const task = reactive({
    currentBatchPages: [{ status: 'completed' }, {
      status, inputFileName: 'PRIVATE.png', errorMessage: issues,
    }],
    get currentPage() { return this.currentBatchPages[this.index] },
    currentBatchJianpuText: 'SECRET SCORE',
    index: 1,
  })
  const load = createLoader({ '../stores/workspace': { useWorkspaceStore: () => task } })
  load('i18n/index.ts').locale.value = 'zh-CN'
  const { useAssistantDraft } = load('composables/useAssistantDraft.ts')
  return { task, form: useAssistantDraft() }
}

test('recognition help offers an editable draft without sending technical details or the score', () => {
  const { form, task } = draftFor([{
    key: 'issue.omrExport',
    detail: 'PRIVATE.png D:/tmp/private.log token=sk-123456789 No regularly spaced lines found',
  }])
  assert.equal(form.draft.value, '')
  assert.ok(form.issueQuestion.value)
  form.fillHelp(form.issueQuestion.value)
  assert.match(form.draft.value, /2/)
  assert.match(form.draft.value, /No regularly spaced lines found/)
  assert.doesNotMatch(form.draft.value, /PRIVATE|token|private|sk-|SECRET/)
  assert.equal(form.includeCurrentJianpu.value, false)
  assert.deepEqual(form.attachment(), {})
  task.index = 0
  assert.equal(form.issueQuestion.value, '')
  form.fillHelp('other prompt')
  assert.doesNotMatch(form.draft.value, /other prompt/)
})

test('safe failure hints keep only a known issue, stage and numeric parameters', () => {
  const { form, task } = draftFor([{
    key: 'issue.timeout', params: { seconds: 120, step: 'HEADS', name: 'PRIVATE' },
  }])
  assert.match(form.issueQuestion.value, /HEADS/)
  assert.match(form.issueQuestion.value, /120/)
  task.currentPage.errorMessage = [{ key: 'issue.timeout', params: { step: 'PRIVATE', seconds: 'sk-PRIVATE' } }]
  assert.doesNotMatch(form.issueQuestion.value, /PRIVATE/)
  task.currentPage.errorMessage = [{ key: 'issue.omr', detail: '乐章 PRIVATE.mvt2.mxl：声部数量不一致。' }]
  assert.match(form.issueQuestion.value, /声部数量不一致/)
  assert.doesNotMatch(form.issueQuestion.value, /PRIVATE/)
  task.currentPage.errorMessage = [{ key: 'issue.render', detail: '第 25 小节符号超出页面可用宽度' }]
  assert.match(form.issueQuestion.value, /25/)
  task.currentPage.errorMessage = [{
    key: 'issue.resolution', params: { pixels: 7 }, detail: 'too low interline value of 7 pixels',
  }]
  assert.match(form.issueQuestion.value, /7 像素/)
  task.currentPage.errorMessage = [{ key: 'issue.request', params: { status: 429 } }]
  assert.match(form.issueQuestion.value, /429/)
  task.currentPage.errorMessage = [{ key: 'issue.xml', params: { line: 15, column: 4 } }]
  assert.match(form.issueQuestion.value, /15 行第 4 列/)
  task.currentPage.errorMessage = [{ key: 'issue.fileId', params: { id: 'PRIVATE' } }]
  assert.doesNotMatch(form.issueQuestion.value, /PRIVATE/)
  task.currentPage.status = 'completed'
  assert.equal(form.issueQuestion.value, '')
})

test('switching from a help draft to a score question respects page boundaries', () => {
  const { form, task } = draftFor([])
  form.fillHelp('怎么导出 PDF？')
  assert.equal(form.draft.value, '怎么导出 PDF？')
  assert.deepEqual(form.attachment(), {})
  form.includeCurrentJianpu.value = true
  assert.throws(() => form.attachment(), /定位当前页/)
  task.currentBatchJianpuText = '// @page 1\n1 |\n// @page 2\n2 |'
  assert.deepEqual(form.attachment(), { score: task.currentBatchJianpuText, pageNumber: 2 })
})

test('diagnostic draft keeps the actionable cause even after generic errors and warnings', () => {
  const { form, task } = draftFor([
    { key: 'warning.other', detail: 'PRIVATE' },
    { key: 'issue.omrInternal', detail: 'RunTable.afterUnmarshal\nNullPointerException at Sheet.java:429' },
  ])
  assert.match(form.issueQuestion.value, /RunTable.afterUnmarshal/)
  assert.doesNotMatch(form.issueQuestion.value, /429|PRIVATE/)
  task.currentPage.errorMessage = [{
    key: 'issue.omrInternal',
    detail: 'FileSystemAlreadyExistsException\nNullPointerException: Sheet.getPages()',
  }]
  assert.match(form.issueQuestion.value, /FileSystemAlreadyExistsException/)
  task.currentPage.errorMessage = [{ key: 'issue.ai', detail: 'HTTP 503 Service unavailable sk-PRIVATE' }]
  assert.match(form.issueQuestion.value, /HTTP 503/)
  assert.doesNotMatch(form.issueQuestion.value, /PRIVATE/)
})
