import { componentSources } from './lib/component-sources.mjs'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { createLoader } from './lib/load-source.mjs'
import { i18nStubUrl, apiClientUrl } from './lib/i18n-stub.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))

function nextTurn() {
  return new Promise((resolve) => setImmediate(resolve))
}

function status(id, state = 'pending', updated = 1, percent = 0) {
  return { task_id: id, status: state, stage: '', percent, updated_at: updated, message: null }
}

function makeProbe(ids) {
  const probe = {
    statuses: new Map(ids.map(id => [id, status(id)])),
    streams: [], polls: [], resultCalls: [], inFlightResults: 0, peakResults: 0,
    activeStreams: 0, peakStreams: 0,
  }
  globalThis.__taskStreamProbe = probe
  return probe
}

async function waitUntil(fn, timeout = 4000) {
  const started = Date.now()
  while (!fn()) {
    if (Date.now() - started > timeout) throw new Error('Timed out waiting for task state')
    await new Promise(r => setTimeout(r, 10))
  }
}

async function loadTaskClient() {

  const { ApiError } = await import(apiClientUrl)
  const getBaseURL = () => 'http://backend'
  const toApiResult = async promise => {
    try { return { data: await promise, error: null } }
    catch (error) { return { data: null, error } }
    }
  const requireData = async promise => {
    const result = await promise
    if (result.error) throw result.error
    return result.data
    }
  const apiFetch = async (path, options) => {
    const p = globalThis.__taskStreamProbe
    if (path === '/tasks/status') {
      const ids = options.json.task_ids
      p.polls.push(ids)
      return {data:{statuses:ids.filter(id=>p.statuses.has(id)).map(id=>p.statuses.get(id)),
        missing_task_ids:ids.filter(id=>!p.statuses.has(id))},error:null}
    }
    const id = path.split('/').at(-1)
    p.resultCalls.push(id)
    p.inFlightResults++
    p.peakResults=Math.max(p.peakResults,p.inFlightResults)
    await new Promise(r=>setTimeout(r,1))
    p.inFlightResults--
    return {data:{...p.statuses.get(id),result:{id}},error:null}
    }
  const authenticatedFetch = async (url, options) => {
    const p = globalThis.__taskStreamProbe
    p.activeStreams++;p.peakStreams=Math.max(p.peakStreams,p.activeStreams)
    const source=new ReadableStream({
      start(controller) {
        let active=true
        const finish=()=>{if(active){active=false;p.activeStreams--}}
        options.signal.addEventListener('abort',()=>{finish();try{controller.error(new Error('aborted'))}catch{}},{once:true})
        p.streams.push({signal:options.signal,emit:event=>controller.enqueue(new TextEncoder().encode('data: '+JSON.stringify(event)+'\n\n')),
        close:()=>{finish();controller.close()}})
      },
    })
    return {ok:true,body:source}
    }

  const load = createLoader({
    './client': { ApiError, getBaseURL, toApiResult, requireData, apiFetch, authenticatedFetch },
    '../api/client': { ApiError, toApiResult, requireData },
    '../i18n': await import(i18nStubUrl),
  })
  return load('composables/taskSession.ts')
}

test('100 waiters use one stream and serial result downloads', async () => {
  const ids = Array.from({length:100}, (_,i)=>'task-'+i)
  const probe = makeProbe(ids)
  const { taskSession } = await loadTaskClient()
  const progress = []
  const results = ids.map(id => taskSession.waitForResult(id, event => progress.push([id,event.task_id])))
  await waitUntil(()=>probe.streams.length===1 && probe.polls.length===1)
  assert.equal(probe.polls[0].length,100)
  const stream=probe.streams[0]
  for (const id of ids) {
    stream.emit(status(id,'running',2,42))
    const terminal=status(id,'completed',3,100)
    probe.statuses.set(id,terminal)
    stream.emit(terminal);stream.emit(terminal)
  }
  const done=await Promise.all(results)
  assert.deepEqual(done.map(r=>r.data?.result.id),ids)
  assert.equal(probe.peakStreams,1)
  assert.equal(probe.peakResults,1)
  assert.equal(probe.resultCalls.length,100)
  assert.ok(progress.every(([id,other])=>id===other))
  assert.equal(stream.signal.aborted,true)
})

test('cancelling one waiter does not cancel the shared connection', async () => {
  const probe=makeProbe(['a','b'])
  const {taskSession}=await loadTaskClient()
  const cancellation=new AbortController()
  const a=taskSession.waitForResult('a',undefined,cancellation.signal)
  const duplicate=taskSession.waitForResult('a')
  const b=taskSession.waitForResult('b')
  await waitUntil(()=>probe.streams.length===1)
  cancellation.abort()
  assert.match((await a).error?.message ?? '',/已取消/)
  assert.equal(probe.streams[0].signal.aborted,false)
  for(const id of ['a','b']){
    const terminal=status(id,'completed',2,100)
    probe.statuses.set(id,terminal)
    probe.streams[0].emit(terminal)
  }
  assert.equal((await duplicate).data?.result.id,'a')
  assert.equal((await b).data?.result.id,'b')
  assert.deepEqual(probe.resultCalls,['a','b'])
  assert.equal(probe.streams[0].signal.aborted,true)
})

test('last cancellation aborts the stream without fallback polling', async () => {
  const probe=makeProbe(['a'])
  const {taskSession}=await loadTaskClient()
  const controller=new AbortController()
  const result=taskSession.waitForResult('a',undefined,controller.signal)
  await waitUntil(()=>probe.streams.length===1)
  controller.abort()
  assert.match((await result).error?.message ?? '',/已取消/)
  await nextTurn()
  assert.equal(probe.streams[0].signal.aborted,true)
  assert.equal(probe.resultCalls.length,0)
})

test('disconnect and lost completion recover from a batch status snapshot', async () => {
  const probe=makeProbe(['a'])
  const {taskSession}=await loadTaskClient()
  const result=taskSession.waitForResult('a')
  await waitUntil(()=>probe.streams.length===1 && probe.polls.length===1)
  probe.statuses.set('a',status('a','completed',2,100))
  probe.streams[0].close()
  assert.equal((await result).data?.result.id,'a')
  assert.deepEqual(probe.resultCalls,['a'])
  assert.equal(probe.peakStreams,1)
})

test('assistant exposes stream cancellation through the stop control and component unmount', () => {
  const storeSource = fs.readFileSync(
    path.resolve(here, '../src/renderer/src/stores/assistant.ts'),
    'utf8',
  )
  const componentSource = componentSources(path.resolve(here, '../src/renderer/src/components/AiAssistant.vue')).source
  assert.match(storeSource, /\bsend,\s*\n\s*abortStream,/)
  assert.match(componentSource, /v-if="assistant\.sending"[\s\S]*@click="stopSending"/)
  assert.match(componentSource, /function stopSending\(\): void \{[\s\S]*assistant\.abortStream\(\)/)
  assert.match(componentSource, /onUnmounted\(\(\) => \{[\s\S]*assistant\.abortStream\(\)/)
})

test('recognition unmount owns task waits and clears its live recognition pages', () => {
  const recognizeSource = componentSources(path.resolve(here, '../src/renderer/src/views/RecognizeView.vue')).source
  assert.match(recognizeSource, /const recognitionWaitControllers = new Set<AbortController>\(\)/)
  assert.match(recognizeSource, /taskSession\.waitForResult\(taskId,[\s\S]*controller\.signal\)/)
  assert.match(
    recognizeSource,
    /onUnmounted\(\(\) => \{[\s\S]*controller\.abort\(\)[\s\S]*clearLiveRecognitionPage\(pageId\)/,
  )
})

test('recognition validates completed task results before using pipeline or AI fields', () => {
  const { isPipelineResponse, isAiTranscribeResponse } = createLoader()('utils/recognitionResults.ts')
  const result = {
    kind: 'pipeline', musicxml_file_id: 'a', jianpu_text: '1 |', svg_file_id: 'b',
    render_pages: [{ svg_file_id: 'b' }, { svg_file_id: 'c' }],
  }
  assert.equal(isPipelineResponse(result), true)
  assert.equal(isPipelineResponse({ ...result, kind: 'recognition' }), false)
  assert.equal(isPipelineResponse({ ...result, render_pages: [] }), false)
  const withoutPreview = {
    ...result, svg_file_id: '', render_pages: [], musicxml_text: '<score-partwise/>',
    jianpu_file_id: 'text', warnings: [{ key: 'warning.previewHeight' }],
  }
  assert.equal(isPipelineResponse(withoutPreview), true)
  assert.equal(isPipelineResponse({ ...withoutPreview, warnings: [] }), false)
  assert.equal(isPipelineResponse({ ...withoutPreview, musicxml_file_id: '' }), false)
  assert.equal(isPipelineResponse({ ...withoutPreview, jianpu_text: '' }), false)
  assert.equal(isPipelineResponse({ ...withoutPreview, svg_file_id: 'old' }), false)
  assert.equal(isPipelineResponse({ ...result, render_pages: [null] }), false)
  assert.equal(isPipelineResponse({ ...result, svg_file_id: 'other' }), false)
  const response = { kind: 'transcription', merged_jianpu_text: '1 |', pages: [] }
  assert.equal(isAiTranscribeResponse(response), true)
  assert.equal(isAiTranscribeResponse({ ...response, kind: 'pipeline' }), false)
})

test('live recognition state is released after its owning page is cleared', async () => {
  const sourcePath = path.resolve(here, '../src/renderer/src/utils/liveRecognitionState.ts')
  const state = createLoader()(sourcePath)

  state.registerLiveRecognitionPage('page-1', 101)
  state.updateLiveRecognitionPage('page-1', {
    taskId: 'task-1',
    progressPercent: 42,
  })
  assert.deepEqual(state.liveRecognitionTaskPatch(101, 'processing'), {
    taskId: 'task-1',
    status: 'processing',
    progressPercent: 42,
    progressMessage: null,
    errorMessage: [],
  })

  state.clearLiveRecognitionPage('page-1')
  assert.deepEqual(state.liveRecognitionTaskPatch(101, 'processing'), {})
})

test('a lost terminal event on a healthy stream is recovered by periodic status polling', async () => {
  const probe=makeProbe(['a'])
  const {taskSession}=await loadTaskClient()
  const progress=[]
  const result=taskSession.waitForResult('a',e=>progress.push(e.percent))
  await waitUntil(()=>probe.streams.length===1 && probe.polls.length===1)
  probe.streams[0].emit(status('a','running',3,75))
  probe.streams[0].emit(status('a','running',2,20))
  probe.statuses.set('a',status('a','completed',4,100))
  assert.equal((await result).data?.result.id,'a')
  assert.ok(progress.includes(75))
  assert.ok(!progress.includes(20))
  assert.equal(probe.streams.length,1)
  assert.deepEqual(probe.resultCalls,['a'])
})

test('more than 200 subscriptions are polled in bounded sequential batches', async () => {
  const ids=Array.from({length:201},(_,i)=>'task-'+i)
  const probe=makeProbe(ids)
  const {taskSession}=await loadTaskClient()
  const controllers=ids.map(()=>new AbortController())
  const results=ids.map((id,i)=>taskSession.waitForResult(id,undefined,controllers[i].signal))
  await waitUntil(()=>probe.polls.length>=2)
  assert.deepEqual(probe.polls.slice(0,2).map(ids=>ids.length),[200,1])
  assert.equal(probe.streams.length,1)
  controllers.forEach(c=>c.abort())
  assert.ok((await Promise.all(results)).every(r=>r.error))
  assert.equal(probe.streams[0].signal.aborted,true)
})


test('恢复识别按任务返回类型写回原页，重复的恢复通知不再次提交', async () => {
  const responses = {
    a: {
      kind: 'pipeline', musicxml_file_id: 'xml', jianpu_text: '1 |',
      svg_file_id: 'svg', render_pages: [{ svg_file_id: 'svg' }],
    },
    b: { kind: 'transcription', pages: [{ page_index: 0 }], merged_jianpu_text: '2 |' },
  }
  const calls = []
  const completed = []
  let remaining = 2
  let finish
  const done = new Promise(resolve => { finish = resolve })
  const store = {
    currentBatchPages: ['a', 'b'].map((taskId, i) => ({
      id: 'page-' + taskId, inputFileName: 'score', inputFileId: 'file',
      taskId, status: 'processing', historyPageId: i + 1, jianpuText: '',
    })),
    beginBackgroundTask() {},
    endBackgroundTask() { if (--remaining === 0) finish() },
  }
  const load = createLoader({
    vue: { ref: value => ({ value }), onUnmounted() {} },
    'naive-ui': { useMessage: () => ({}) },
    '../stores/workspace': { useWorkspaceStore: () => store },
    '../stores/settings': { useSettingsStore: () => ({}) },
    '../stores/log': { useLogStore: () => ({}) },
    '../api/pipeline': {}, '../api/ai': {}, '../api/files': {}, '../api/history': {}, '../../api/history': {},
    '../i18n': { t: key => key },
    '../api/client': { requireData: request => request },
    './taskSession': { taskSession: { async waitForResult(taskId) {
      calls.push(taskId)
      await nextTurn()
      return { result: responses[taskId] }
    } } },
    './useRecognitionPublication': { useRecognitionPublication: () => ({}) },
    './useBatchTranscription': { useBatchTranscription: () => ({
      readyOmrPages: new Map(),
      stagePipelineResult: (target, id, result) => completed.push([target.pageId, id, result]),
    }) },
    './useRecognitionResults': { useRecognitionResults: () => ({
      failTarget: (_target, _history, error) => assert.fail(error),
      applyAiResult: (target, result, id) => completed.push([target.pageId, id, result]),
    }) },
  })
  const recognition = load('composables/useRecognition.ts').useRecognition()
  await recognition.resumeInterruptedRecognitionTasks()
  await recognition.resumeInterruptedRecognitionTasks()
  await done
  assert.deepEqual(calls, ['a', 'b'])
  assert.deepEqual(completed, [['page-a', 'a', responses.a], ['page-b', 2, responses.b]])
})
