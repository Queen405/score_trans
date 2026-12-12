import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const load = createLoader()
const utils = load('utils/jianpuPageSections.ts')
const { jianpuMeasureIndex } = load('utils/jianpuMeasureIndex.ts')
const taskState = load('utils/taskEventState.ts')
const asyncCoordination = load('utils/asyncCoordination.ts')
const recognitionHistory = load('utils/recognitionHistory.ts')

test('completed task events bypass the progress callback', () => {
  let progressCalls = 0
  const disposition = taskState.dispatchTaskProgress(
    { status: 'completed' },
    () => {
      progressCalls += 1
      throw new Error('terminal events must not be reported as progress')
    },
  )

  assert.equal(disposition, 'completed')
  assert.equal(progressCalls, 0)
})

test('running task events still reach the progress callback', () => {
  let receivedStatus = ''
  const disposition = taskState.dispatchTaskProgress(
    { status: 'running' },
    (event) => {
      receivedStatus = event.status
    },
  )

  assert.equal(disposition, 'progress')
  assert.equal(receivedStatus, 'running')
})

test('page updates with the same id execute in submission order', async () => {
  const queue = asyncCoordination.createKeyedAsyncQueue()
  const events = []
  let releaseWaiting
  const waitingGate = new Promise((resolve) => {
    releaseWaiting = resolve
  })

  const waiting = queue.enqueue(17, async () => {
    events.push('waiting:start')
    await waitingGate
    events.push('waiting:end')
    return 'waiting'
  })
  const completed = queue.enqueue(17, async () => {
    events.push('completed:start')
    events.push('completed:end')
    return 'completed'
  })

  await new Promise((resolve) => setImmediate(resolve))
  assert.deepEqual(events, ['waiting:start'])

  releaseWaiting()
  assert.deepEqual(await Promise.all([waiting, completed]), ['waiting', 'completed'])
  assert.deepEqual(events, [
    'waiting:start',
    'waiting:end',
    'completed:start',
    'completed:end',
  ])
})

test('a failed page update does not block the next update', async () => {
  const queue = asyncCoordination.createKeyedAsyncQueue()
  const failed = queue.enqueue(23, async () => {
    throw new Error('network failed')
  })
  const completed = queue.enqueue(23, async () => 'completed')

  await assert.rejects(failed, /network failed/)
  assert.equal(await completed, 'completed')
})

test('invalidating a request epoch rejects an older history snapshot', () => {
  const epoch = asyncCoordination.createRequestEpoch()
  const staleRequest = epoch.begin()

  epoch.invalidate()

  assert.equal(epoch.isCurrent(staleRequest), false)
  const currentRequest = epoch.begin()
  assert.equal(epoch.isCurrent(currentRequest), true)
})

test('partial recognition snapshots every source page in stable order', () => {
  const pages = Array.from({ length: 10 }, (_, index) => ({
    id: `page-${index + 1}`,
    inputFileName: `第${index + 1}页.png`,
    inputFileId: `input-${index + 1}`,
    originalFileId: '',
    musicxmlFileId: '',
    jianpuText: '',
    ocrText: '',
    svgFileId: '',
    startMeasureNumber: null,
  }))

  const snapshot = recognitionHistory.buildHistoryBatchSnapshot(
    pages,
    new Set(['page-2', 'page-7']),
  )

  assert.deepEqual(snapshot.pageIds, pages.map((page) => page.id))
  assert.equal(snapshot.pages.length, 10)
  assert.equal(snapshot.pages[1].status, 'processing')
  assert.equal(snapshot.pages[6].status, 'processing')
  assert.equal(
    snapshot.pages.filter((page) => page.status === 'unrecognized').length,
    8,
  )
  assert.equal(snapshot.pages[9].input_file_id, 'input-10')
})

test('recognition resolves a restored batch through the stable history page id', () => {
  const restoredPages = [
    { id: 'restored-1', batchId: 'restored-batch', historyPageId: 101 },
    { id: 'restored-2', batchId: 'restored-batch', historyPageId: 102 },
  ]

  const batchPages = recognitionHistory.recognitionBatchPagesForPage(
    restoredPages,
    'original-1',
    101,
  )

  assert.deepEqual(batchPages.map((page) => page.id), ['restored-1', 'restored-2'])
})

test('unrecognized pages are neutral for completed-batch rendering', () => {
  assert.equal(
    recognitionHistory.isRecognitionBatchReadyForRender([
      'completed',
      'unrecognized',
      'unrecognized',
    ]),
    true,
  )
  assert.equal(
    recognitionHistory.isRecognitionBatchReadyForRender([
      'unrecognized',
      'unrecognized',
    ]),
    false,
  )
  for (const blockingStatus of ['pending', 'processing', 'waiting', 'failed']) {
    assert.equal(
      recognitionHistory.isRecognitionBatchReadyForRender([
        'completed',
        blockingStatus,
        'unrecognized',
      ]),
      false,
    )
  }
})

test('partial recognition keeps page markers for every source page', () => {
  const text = utils.composeJianpuPageText(
    Array.from({ length: 10 }, (_, index) => ({
      inputFileName: `page-${index + 1}.png`,
      jianpuText: index === 1 || index === 6 ? '1 2 3 4 |' : '',
    })),
  )

  assert.equal(utils.parseJianpuPageSections(text).length, 10)
  assert.deepEqual(
    jianpuMeasureIndex(text).labels.filter((label) => label.startsWith('P')),
    Array.from({ length: 10 }, (_, index) => `P${index + 1}`),
  )
})

test('history writes serialize per page, including a prior failed request', async () => {
  let release
  const first = new Promise(resolve => { release = resolve })
  const started = []
  const load = createLoader({
    '../../api/history': { historyApi: {
      updatePage(id, patch) {
        started.push([id, patch.status])
        return patch.status === 'processing' ? first : Promise.resolve({ data: { id }, error: null })
      },
    } },
  })
  const { saveRecognitionPage } = load('composables/recognition/pageWrites.ts')
  const waiting = saveRecognitionPage(1, { status: 'processing' })
  const next = saveRecognitionPage(1, { status: 'completed' })
  await saveRecognitionPage(2, { status: 'failed' })
  assert.deepEqual(started, [[1, 'processing'], [2, 'failed']])
  release({ data: null, error: new Error('failed') })
  assert.ok((await waiting).error)
  assert.equal((await next).data.id, 1)
  assert.deepEqual(started.at(-1), [1, 'completed'])
})

test('late polls cannot roll back progress or restart completed tasks', () => {
  const current = { status: 'running', updated_at: 10 }
  const done = { status: 'completed', updated_at: 9 }
  assert.equal(taskState.advancesTask(current, { status: 'pending', updated_at: 9 }), false)
  assert.equal(taskState.advancesTask(current, done), true)
  assert.equal(taskState.advancesTask(done, current), false)
  assert.equal(taskState.advancesTask(done, done), false)
})
