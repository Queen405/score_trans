import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const here = path.dirname(fileURLToPath(import.meta.url))
let moduleSequence = 0

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString('base64')}#${++moduleSequence}`
}

function compile(sourcePath, replacements = {}) {
  let output = ts.transpileModule(fs.readFileSync(sourcePath, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
    fileName: sourcePath,
  }).outputText
  for (const [from, to] of Object.entries(replacements)) {
    output = output.replaceAll(from, to)
  }
  return moduleUrl(output)
}

async function loadStore(api) {
  globalThis.__assistantBehaviorApi = {
    listChatRuns: async () => ({ data: [], error: null }),
    getChatMessagePage: async (id) => {
      const result = await api.getChatMessages(id)
      return {
        data: result.data ? { messages: result.data, has_more: false } : null,
        error: result.error,
      }
    },
    ...api,
  }
  const apiUrl = moduleUrl('export const aiApi = globalThis.__assistantBehaviorApi')
  const clientUrl = moduleUrl(`
    export const requireData = async (promise) => {
      const result = await promise
      if (result.error) throw result.error
      return result.data
    }
  `)
  const piniaUrl = moduleUrl('export const defineStore = (_id, setup) => setup')
  const vueUrl = moduleUrl(`export const ref = (value) => ({ value })
export const computed = (getter) => ({ get value() { return getter() } })`)
  const storePath = path.resolve(here, '../src/renderer/src/stores/assistant.ts')
  const url = compile(storePath, {
    "'../api/ai'": `'${apiUrl}'`,
    "'../api/client'": `'${clientUrl}'`,
    "'pinia'": `'${piniaUrl}'`,
    "'vue'": `'${vueUrl}'`,
  })
  const { useAssistantStore } = await import(url)
  return useAssistantStore()
}

function message(id, sessionId, content, role = 'assistant') {
  return { id, session_id: sessionId, role, content, created_at: '' }
}

function deferred() {
  let resolve
  const promise = new Promise((resolvePromise) => { resolve = resolvePromise })
  return { promise, resolve }
}

async function loadAiApi(chunks) {
  const encoder = new TextEncoder()
  const clientUrl = moduleUrl(`
    export class ApiError extends Error {}
    export const BASE_URL = () => 'http://backend'
    export const apiFetch = async () => { throw new Error('unused') }
    export const apiSuccess = (data) => ({ data, error: null })
    export const apiFailure = (error) => ({ data: null, error })
    export const authenticatedFetch = async () => ({
      ok: true,
      body: {
        getReader() {
          let index = 0
          return {
            read: async () => index < globalThis.__assistantSseChunks.length
              ? { done: false, value: globalThis.__assistantSseChunks[index++] }
              : { done: true },
            cancel: async () => {},
          }
        },
      },
    })
  `)
  const i18nUrl = moduleUrl("export const t = (key) => key === 'runtime.api.aiInterrupted' ? 'AI response interrupted' : key")
  globalThis.__assistantSseChunks = chunks.map((chunk) => encoder.encode(chunk))
  const apiPath = path.resolve(here, '../src/renderer/src/api/ai.ts')
  const url = compile(apiPath, {
    "'./client'": `'${clientUrl}'`,
    "'../i18n'": `'${i18nUrl}'`,
  })
  return (await import(url)).aiApi
}

test('latest session selection wins when message requests resolve out of order', async () => {
  const pending = new Map()
  const store = await loadStore({
    getChatMessages(id) {
      const request = deferred()
      pending.set(id, request)
      return request.promise
    },
  })
  const selectA = store.selectSession('A')
  const selectB = store.selectSession('B')
  pending.get('B').resolve({ data: [message(2, 'B', 'B messages')], error: null })
  await selectB
  pending.get('A').resolve({ data: [message(1, 'A', 'A messages')], error: null })
  await selectA

  assert.equal(store.currentSessionId.value, 'B')
  assert.deepEqual(store.messages.value.map((item) => item.content), ['B messages'])
})

test('interrupted stream reconciles persisted messages and remains an error', async () => {
  const persisted = [
    message(1, 'S', 'question', 'user'),
    message(2, 'S', 'complete on server'),
  ]
  const store = await loadStore({
    async streamChat(_request, handlers) {
      handlers.onSession?.('S')
      handlers.onDelta?.('partial')
      return { data: null, error: new Error('AI response interrupted') }
    },
    async getChatMessages(id) {
      assert.equal(id, 'S')
      return { data: persisted, error: null }
    },
  })

  await assert.rejects(store.send('question'), /interrupted/)
  assert.equal(store.error.value, 'AI response interrupted')
  assert.equal(store.sending.value, false)
  assert.deepEqual(store.messages.value, persisted)
  assert.ok(store.messages.value.every((item) => item.id > 0))
})

test('abort restores a false completion result and removes temporary messages', async () => {
  const store = await loadStore({
    streamChat(_request, _handlers, signal) {
      return new Promise((resolve) => {
        signal.addEventListener('abort', () => resolve({ data: undefined, error: null }), { once: true })
      })
    },
  })

  const pending = store.send('keep this draft')
  store.abortStream()
  assert.equal(await pending, false)
  assert.equal(store.messages.value.length, 0)
  assert.equal(store.sending.value, false)
})

test('delete failure is visible to the caller and does not remove the session', async () => {
  const existing = { id: 'S', title: 'Session', created_at: '', updated_at: '' }
  const store = await loadStore({
    async deleteChatSession() {
      return { data: null, error: new Error('database locked') }
    },
  })
  store.sessions.value = [existing]
  store.currentSessionId.value = 'S'

  await assert.rejects(store.deleteSession('S'), /database locked/)
  assert.equal(store.error.value, 'database locked')
  assert.deepEqual(store.sessions.value, [existing])
})

test('SSE EOF without done is an interrupted result, not success', async () => {
  const api = await loadAiApi([
    'event: session\ndata: {"session_id":"S"}\n\n',
    'event: delta\ndata: {"content":"partial"}\n\n',
  ])
  let delta = ''
  const result = await api.streamChat(
    { message: 'question' },
    { onDelta(content) { delta += content } },
  )

  assert.equal(delta, 'partial')
  assert.equal(result.data, null)
  assert.match(result.error?.message ?? '', /interrupted/)
})

test('SSE done completes successfully with CRLF framing and split UTF-8 chunks', async () => {
  const payload = [
    'event: session\r\ndata: {"session_id":"S"}\r\n\r\n',
    'event: delta\r\ndata: {"content":"你好"}\r\n\r\n',
    'event: done\r\ndata: {"session_id":"S","message":null,"messages":[]}\r\n\r\n',
  ].join('')
  const bytes = new TextEncoder().encode(payload)
  const chineseByteOffset = bytes.findIndex((value, index) => value === 0xbd && bytes[index - 1] === 0xe5)
  const splitAt = chineseByteOffset > 0 ? chineseByteOffset : Math.floor(bytes.length / 2)
  const api = await loadAiApi([])
  globalThis.__assistantSseChunks = [bytes.slice(0, splitAt), bytes.slice(splitAt)]
  let done = null
  let delta = ''
  const result = await api.streamChat(
    { message: 'question' },
    {
      onDelta(content) { delta += content },
      onDone(response) { done = response },
    },
  )

  assert.equal(result.error, null)
  assert.equal(delta, '你好')
  assert.equal(done?.session_id, 'S')
})

test('shared page selector returns the edited batch section rather than stale page text', async () => {
  const syntaxUrl = moduleUrl(`
    export const findLyricBlockRange = () => null
    export const lyricBlockLineIndexes = () => []
  `)
  const helperPath = path.resolve(here, '../src/renderer/src/utils/jianpuPageSections.ts')
  const { jianpuPageTextAtIndex } = await import(compile(helperPath, {
    "'./jianpuSyntax'": `'${syntaxUrl}'`,
  }))
  const batchText = [
    '// @page 1 name="first.pdf"',
    '1=C',
    '4/4',
    '1 2 3 4 |',
    '// @page 2 name="second.pdf"',
    '5 6 7 1 |',
  ].join('\n')

  assert.equal(
    jianpuPageTextAtIndex(batchText, 1, 'stale recognized page'),
    '5 6 7 1 |',
  )
  assert.equal(jianpuPageTextAtIndex('1=C\n4/4\n1 2 |', 0), '1=C\n4/4\n1 2 |')
})

test('returning to a background stream after done loads durable messages', async () => {
  const durable = {
    A: [message(1, 'A', 'question', 'user'), message(2, 'A', 'answer')],
    B: [message(3, 'B', 'B history')],
  }
  const store = await loadStore({
    async streamChat(_request, handlers) {
      handlers.onSession?.('A')
      handlers.onDelta?.('answer')
      await store.selectSession('B')
      handlers.onDone?.({ session_id: 'A', message: durable.A[1], messages: durable.A })
      await store.selectSession('A')
      return { data: undefined, error: null }
    },
    async getChatMessages(id) {
      return { data: durable[id], error: null }
    },
    async listChatSessions() {
      return { data: [], error: null }
    },
  })
  store.currentSessionId.value = 'A'

  assert.equal(await store.send('question'), true)
  assert.equal(store.currentSessionId.value, 'A')
  assert.deepEqual(store.messages.value, durable.A)
})

test('stream completion preserves loaded history, prior reasoning, and prior answers', async () => {
  const previous = [
    message(1, 'S', 'previous question', 'user'),
    message(2, 'S', '<think>keep this reasoning</think>keep this answer'),
  ]
  const latest = [
    message(3, 'S', 'new question', 'user'),
    message(4, 'S', '<think>new reasoning</think>new answer'),
  ]
  const store = await loadStore({
    async getChatMessages() { return { data: previous.map((item) => ({ ...item })), error: null } },
    async streamChat(_request, handlers) {
      handlers.onDelta?.('<think>new reasoning</think>new answer')
      handlers.onDone?.({ session_id: 'S', message: latest[1], messages: latest })
      return { data: undefined, error: null }
    },
    async listChatSessions() { return { data: [], error: null } },
  })

  await store.selectSession('S')
  assert.equal(await store.send('new question'), true)

  assert.deepEqual(store.messages.value, [...previous, ...latest])
  assert.equal(store.messages.value[1].content, '<think>keep this reasoning</think>keep this answer')
  assert.equal(store.hasMoreMessages.value, true)
})

test('malformed done event is rejected instead of corrupting message state', async () => {
  const api = await loadAiApi([
    'event: done\ndata: {"session_id":"","messages":"not-an-array"}\n\n',
  ])
  const result = await api.streamChat({ message: 'question' }, {})

  assert.equal(result.data, null)
  assert.match(result.error?.message ?? '', /interrupted/)
})

test('sending invalidates an older history read before temporary stream messages', async () => {
  const history = deferred()
  const store = await loadStore({
    getChatMessages() {
      return history.promise
    },
    async streamChat(_request, handlers) {
      history.resolve({ data: [message(1, 'S', 'stale history')], error: null })
      await new Promise((resolve) => setImmediate(resolve))
      handlers.onSession?.('S')
      handlers.onDelta?.('live answer')
      assert.ok(store.messages.value.some((item) => item.id < 0 && item.content === 'live answer'))
      handlers.onDone?.({
        session_id: 'S',
        message: message(3, 'S', 'live answer'),
        messages: [message(2, 'S', 'question', 'user'), message(3, 'S', 'live answer')],
      })
      return { data: undefined, error: null }
    },
    async listChatSessions() {
      return { data: [], error: null }
    },
  })
  const selecting = store.selectSession('S')
  const sending = store.send('question')
  await Promise.all([selecting, sending])

  assert.equal(store.messages.value.at(-1)?.content, 'live answer')
})

test('late create-session response cannot override a newer user selection', async () => {
  const creating = deferred()
  const store = await loadStore({
    createChatSession() {
      return creating.promise
    },
    async getChatMessages(id) {
      return { data: [message(1, id, `${id} history`)], error: null }
    },
  })
  const pendingCreate = store.createSession()
  await store.selectSession('B')
  creating.resolve({
    data: { id: 'NEW', title: 'New', created_at: '', updated_at: '' },
    error: null,
  })
  await pendingCreate

  assert.equal(store.currentSessionId.value, 'B')
  assert.deepEqual(store.messages.value.map((item) => item.content), ['B history'])
  assert.ok(store.sessions.value.some((item) => item.id === 'NEW'))
})

test('completed recovered run replaces temporary messages with durable exchange', async () => {
  const run = {
    id: 'run-recovered', session_id: 'S', client_request_id: 'request-recovered',
    status: 'streaming', user_content: 'recovered question', assistant_content: 'partial',
    error: null, provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: null,
  }
  const durable = [
    message(1, 'S', 'recovered question', 'user'),
    message(2, 'S', 'complete answer'),
  ]
  const store = await loadStore({
    async getChatMessages() { return { data: durable.map((item) => ({ ...item })), error: null } },
    async listChatRuns() { return { data: [run], error: null } },
    async getChatRun() {
      return { data: { ...run, status: 'completed', assistant_content: 'complete answer' }, error: null }
    },
    async listChatSessions() { return { data: [], error: null } },
  })

  await store.selectSession('S')
  await new Promise((resolve) => setImmediate(resolve))

  assert.deepEqual(store.messages.value, durable)
  assert.equal(store.activeRun.value?.status, 'completed')
  assert.equal(store.sending.value, false)
})

test('stop requests server cancellation for the active run before local abort', async () => {
  const cancelled = []
  const run = {
    id: 'run-live', session_id: '', client_request_id: 'request-live',
    status: 'streaming', user_content: 'question', assistant_content: '',
    error: null, provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: null,
  }
  const store = await loadStore({
    streamChat(_request, handlers, signal) {
      handlers.onRun?.(run)
      return new Promise((resolve) => {
        signal.addEventListener('abort', () => resolve({ data: undefined, error: null }), { once: true })
      })
    },
    async cancelChatRun(id) {
      cancelled.push(id)
      return { data: { ...run, status: 'cancel_requested' }, error: null }
    },
    async getChatRun() {
      return { data: { ...run, status: 'cancelled' }, error: null }
    },
    async getChatMessages() { return { data: [], error: null } },
    async listChatSessions() { return { data: [], error: null } },
  })

  const pending = store.send('question')
  store.abortStream()
  await pending
  await new Promise((resolve) => setImmediate(resolve))

  assert.deepEqual(cancelled, ['run-live'])
  assert.equal(store.activeRun.value?.status, 'cancelled')
  assert.equal(store.sending.value, false)
})

test('failed run history restores its question, partial answer, and error', async () => {
  const run = {
    id: 'run-failed', session_id: 'S', client_request_id: 'request-failed',
    status: 'failed', user_content: 'failed question', assistant_content: 'partial failure',
    error: 'provider offline', provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: '',
  }
  const store = await loadStore({
    async getChatMessages() { return { data: [], error: null } },
    async listChatRuns() { return { data: [run], error: null } },
  })

  await store.selectSession('S')

  assert.equal(store.sending.value, false)
  assert.equal(store.error.value, 'provider offline')
  assert.deepEqual(
    store.messages.value.map((item) => [item.role, item.content]),
    [['user', 'failed question'], ['assistant', 'partial failure']],
  )
})

test('different sessions stream independently without cross-session state changes', async () => {
  const streams = new Map()
  const durable = {
    A: [message(1, 'A', 'A question', 'user'), message(2, 'A', 'A answer')],
    B: [message(3, 'B', 'B question', 'user'), message(4, 'B', 'B answer')],
  }
  const store = await loadStore({
    streamChat(request, handlers) {
      const pending = deferred()
      streams.set(request.session_id, { pending, handlers })
      return pending.promise
    },
    async getChatMessages(id) { return { data: durable[id], error: null } },
    async listChatSessions() { return { data: [], error: null } },
  })
  store.currentSessionId.value = 'A'
  const sendingA = store.send('A question')
  await store.selectSession('B')
  const sendingB = store.send('B question')

  assert.equal(streams.size, 2, 'B must be allowed to start while A is active')
  streams.get('B').handlers.onDone({ session_id: 'B', message: durable.B[1], messages: durable.B })
  streams.get('B').pending.resolve({ data: undefined, error: null })
  await sendingB
  assert.equal(store.sending.value, false)
  assert.equal(store.hasActiveGenerations.value, true, 'A is still active')

  await store.selectSession('A')
  streams.get('A').handlers.onDone({ session_id: 'A', message: durable.A[1], messages: durable.A })
  streams.get('A').pending.resolve({ data: undefined, error: null })
  await sendingA
  assert.deepEqual(store.messages.value, durable.A)
  assert.equal(store.hasActiveGenerations.value, false)

  await store.selectSession('B')
  assert.deepEqual(store.messages.value, durable.B)
})

test('stop-all cancellation is isolated to each active session run', async () => {
  const cancelled = []
  const store = await loadStore({
    streamChat(request, handlers) {
      const run = {
        id: `run-${request.session_id}`, session_id: request.session_id,
        client_request_id: request.client_request_id, status: 'streaming',
        user_content: request.message, assistant_content: '', error: null,
        provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: null,
      }
      handlers.onRun?.(run)
      return new Promise(() => {})
    },
    async cancelChatRun(id) {
      cancelled.push(id)
      const sessionId = id.slice(-1)
      return {
        data: {
          id, session_id: sessionId, client_request_id: `request-${sessionId}`,
          status: 'cancel_requested', user_content: 'question', assistant_content: '',
          error: null, provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: null,
        },
        error: null,
      }
    },
    async getChatMessages(id) { return { data: [], error: null } },
    async getChatRun(id) {
      const sessionId = id.slice(-1)
      return {
        data: {
          id, session_id: sessionId, client_request_id: `request-${sessionId}`,
          status: 'cancelled', user_content: 'question', assistant_content: '',
          error: null, provider: 'fake', model: 'fake', created_at: '', updated_at: '', completed_at: '',
        },
        error: null,
      }
    },
    async listChatSessions() { return { data: [], error: null } },
  })
  store.currentSessionId.value = 'A'
  void store.send('A question')
  await store.selectSession('B')
  void store.send('B question')

  await store.stopAllGenerations()

  assert.deepEqual(cancelled.sort(), ['run-A', 'run-B'])
})

test('workbench context localizes page selection and diagnostics with a stable hash', async () => {
  const syntaxUrl = moduleUrl(`
    export const findLyricBlockRange = () => null
    export const lyricBlockLineIndexes = () => []
  `)
  const sectionsPath = path.resolve(here, '../src/renderer/src/utils/jianpuPageSections.ts')
  const sectionsUrl = compile(sectionsPath, { "'./jianpuSyntax'": `'${syntaxUrl}'` })
  const hashUrl = moduleUrl("export const hashJianpuText = async (text) => `hash:${text}`")
  const contextPath = path.resolve(here, '../src/renderer/src/utils/assistantContext.ts')
  const contextUrl = compile(contextPath, {
    "'./jianpuTextState'": `'${hashUrl}'`,
    "'./jianpuPageSections'": `'${sectionsUrl}'`,
  })
  const { buildAssistantContext } = await import(contextUrl)
  const pageText = '5 6 7 1 |'
  const batchText = `// @page 1 name="one.pdf"\n1=C\n4/4\n1 2 3 4 |\n// @page 2 name="two.pdf"\n${pageText}`
  const offset = batchText.indexOf(pageText)
  const diagnostic = {
    id: 'd1', message: 'check', severity: 'error', start: offset + 2,
    end: offset + 5, line: 6, column: 3, measure: '1',
  }

  const context = await buildAssistantContext({
    attached: true,
    batchId: 'batch-1',
    batchText,
    pageId: 'page-2',
    pageIndex: 1,
    pageName: 'two.pdf',
    jianpuText: pageText,
    selection: { start: offset + 2, end: offset + 7 },
    diagnostics: [diagnostic],
    locale: 'zh-CN',
    originalFileId: 'original-2',
  })

  assert.equal(context.text_hash, `hash:${pageText}`)
  assert.deepEqual(context.selection, { start: 2, end: 7 })
  assert.equal(context.diagnostics[0].start, 2)
  assert.equal(context.diagnostics[0].end, 5)
  assert.equal(context.page_id, 'page-2')
  assert.equal(context.original_file_id, 'original-2')

  const detached = await buildAssistantContext({
    attached: false, batchId: null, batchText: '', pageId: '', pageIndex: 0,
    pageName: '', jianpuText: '', selection: null, diagnostics: [], locale: 'en-US',
  })
  assert.equal(detached.locale, 'en-US')
  assert.equal(detached.jianpu_text, '')
  assert.equal(detached.page_id, undefined)
})

test('store forwards the immutable workbench context without legacy text duplication', async () => {
  const context = { jianpu_text: '1 |', text_hash: 'hash-1', locale: 'zh-CN', page_index: 0 }
  const store = await loadStore({
    async streamChat(request, handlers) {
      assert.equal(request.context, context)
      assert.equal(request.jianpu_text, undefined)
      handlers.onDone({ session_id: 'S', message: null, messages: [] })
      return { data: undefined, error: null }
    },
    async listChatSessions() { return { data: [], error: null } },
  })

  assert.equal(await store.send('question', context), true)
})

test('assistant edit proposals bind the source run and support page or selection scope', async () => {
  const textDiffPath = path.resolve(here, '../src/renderer/src/utils/textDiff.ts')
  const textDiffUrl = compile(textDiffPath)
  const editPath = path.resolve(here, '../src/renderer/src/utils/assistantEdits.ts')
  const { extractAssistantEditProposal, buildAssistantLineDiff } = await import(compile(editPath, {
    "'./textDiff'": `'${textDiffUrl}'`,
  }))
  const run = {
    id: 'run-edit', session_id: 'S', client_request_id: 'request-edit', status: 'completed',
    user_content: 'edit', assistant_content: '', error: null, provider: 'fake', model: 'fake',
    created_at: '', updated_at: '', completed_at: '', context_truncated: false,
    context: {
      batch_id: null, page_id: '', page_index: 0, jianpu_text: '1=C\n4/4\n1 2 3 4 |',
      text_hash: 'base-hash', selection: { start: 10, end: 11 }, diagnostics: [], locale: 'zh-CN',
    },
  }
  const pageMessage = {
    id: 1, session_id: 'S', role: 'assistant', created_at: '', run_id: 'run-edit',
    content: '```jianpu\n1=C\n4/4\n2 2 3 4 |\n```',
  }
  const page = extractAssistantEditProposal(pageMessage, run)
  assert.equal(page.scope, 'page')
  assert.equal(page.proposedText, '1=C\n4/4\n2 2 3 4 |')
  assert.equal(page.baseHash, 'base-hash')

  const selectionMessage = {
    ...pageMessage,
    content: '```jianpu-selection\n5\n```',
  }
  const selection = extractAssistantEditProposal(selectionMessage, run)
  assert.equal(selection.scope, 'selection')
  assert.equal(selection.proposedText, '1=C\n4/4\n1 5 3 4 |')

  assert.equal(extractAssistantEditProposal(pageMessage, { ...run, id: 'other-run' }), null)
  assert.equal(extractAssistantEditProposal({ ...pageMessage, content: '```jianpu\n1 |\n```\n```jianpu\n2 |\n```' }, run), null)

  const diff = buildAssistantLineDiff('1 |\n2 |', '1 |\n3 |')
  assert.ok(diff.some((line) => line.kind === 'removed' && line.text === '2 |'))
  assert.ok(diff.some((line) => line.kind === 'added' && line.text === '3 |'))
})

test('older message pages prepend without replacing the active stream suffix', async () => {
  const store = await loadStore({
    async getChatMessagePage(_id, beforeId) {
      return beforeId === undefined
        ? { data: { messages: [message(2, 'S', 'two'), message(3, 'S', 'three')], has_more: true }, error: null }
        : { data: { messages: [message(1, 'S', 'one')], has_more: false }, error: null }
    },
    async listChatRuns() { return { data: [], error: null } },
  })
  await store.selectSession('S')

  await store.loadOlderMessages()

  assert.deepEqual(store.messages.value.map((item) => item.id), [1, 2, 3])
  assert.equal(store.hasMoreMessages.value, false)
})

test('assistant drafts are isolated, bounded, and resilient to invalid storage', async () => {
  const values = new Map()
  globalThis.localStorage = {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
  }
  const draftPath = path.resolve(here, '../src/renderer/src/utils/assistantDrafts.ts')
  const drafts = await import(compile(draftPath))
  drafts.saveAssistantDraft('A', 'draft A')
  drafts.saveAssistantDraft('B', 'draft B')
  drafts.saveAssistantDraft('A', '')
  assert.equal(drafts.loadAssistantDraft('A'), '')
  assert.equal(drafts.loadAssistantDraft('B'), 'draft B')
  for (let index = 0; index < 55; index += 1) drafts.saveAssistantDraft(`S${index}`, `draft ${index}`)
  assert.equal(drafts.loadAssistantDraft('S54'), 'draft 54')
  values.set('score-trans-ai-assistant-drafts-v1', '{invalid')
  assert.equal(drafts.loadAssistantDraft('S54'), '')
  delete globalThis.localStorage
})

test('full-page proposals preserve the source terminal newline without an extra hunk', async () => {
  const textDiffPath = path.resolve(here, '../src/renderer/src/utils/textDiff.ts')
  const editPath = path.resolve(here, '../src/renderer/src/utils/assistantEdits.ts')
  const { extractAssistantEditProposal, buildAssistantEditHunks } = await import(compile(editPath, {
    "'./textDiff'": `'${compile(textDiffPath)}'`,
  }))
  const newline = String.fromCharCode(10)
  const base = ['1=C', '4/4', '1 2 3 4 |', ''].join(newline)
  const run = {
    id: 'run-newline', session_id: 'S', client_request_id: 'request-newline', status: 'completed',
    user_content: 'edit', assistant_content: '', error: null, provider: 'fake', model: 'fake',
    created_at: '', updated_at: '', completed_at: '', context_truncated: false,
    context: {
      batch_id: null, page_id: '', page_index: 0, jianpu_text: base,
      text_hash: 'base-hash', selection: null, diagnostics: [], locale: 'zh-CN',
    },
  }
  const changed = ['1=C', '4/4', '2 2 3 4 |'].join(newline)
  const message = {
    id: 1, session_id: 'S', role: 'assistant', created_at: '', run_id: 'run-newline',
    content: ('```jianpu' + newline + changed + newline + '```').replaceAll(newline, String.fromCharCode(13, 10)),
  }
  const proposal = extractAssistantEditProposal(message, run)
  assert.equal(proposal.proposedText, changed + newline)
  assert.ok(!proposal.proposedText.includes(String.fromCharCode(13)))
  assert.equal(buildAssistantEditHunks(proposal.baseText, proposal.proposedText).length, 1)
})

test('review validation distinguishes pre-existing errors from newly introduced errors', async () => {
  const textDiffPath = path.resolve(here, '../src/renderer/src/utils/textDiff.ts')
  const editPath = path.resolve(here, '../src/renderer/src/utils/assistantEdits.ts')
  const { countIntroducedAssistantErrors } = await import(compile(editPath, {
    "'./textDiff'": `'${compile(textDiffPath)}'`,
  }))
  const existing = {
    severity: 'error', measure: '3', message: '第 1 声线超拍', line: 6, column: 1,
  }
  const shifted = { ...existing, line: 8, column: 2 }
  const introduced = {
    severity: 'error', measure: '4', message: '新增结构错误', line: 9, column: 1,
  }

  assert.equal(countIntroducedAssistantErrors([existing], [shifted]), 0)
  assert.equal(countIntroducedAssistantErrors([existing], [shifted, introduced]), 1)
  assert.equal(countIntroducedAssistantErrors([existing], []), 0)
})

test('think splitting never treats fenced examples as provider reasoning', async () => {
  const dompurifyUrl = moduleUrl('export default { addHook() {} }')
  const markedUrl = moduleUrl('export const marked = { parse: () => "" }')
  const formattingPath = path.resolve(here, '../src/renderer/src/utils/messageFormatting.ts')
  const { splitAssistantContent } = await import(compile(formattingPath, {
    "'dompurify'": `'${dompurifyUrl}'`,
    "'marked'": `'${markedUrl}'`,
  }))
  const blocks = splitAssistantContent('<think>reason</think>answer\n```text\n<think>example</think>\n```')

  assert.deepEqual(
    blocks.map((block) => block.kind),
    ['think', 'markdown'],
  )
  assert.equal(blocks[0].content, 'reason')
  assert.ok(blocks[1].content.includes('<think>example</think>'))
})

test('edit hunks support partial acceptance, rejection, and rebasing remaining work', async () => {
  const textDiffUrl = compile(path.resolve(here, '../src/renderer/src/utils/textDiff.ts'))
  const editPath = path.resolve(here, '../src/renderer/src/utils/assistantEdits.ts')
  const {
    buildAssistantEditHunks,
    applyAssistantHunks,
  } = await import(compile(editPath, { "'./textDiff'": `'${textDiffUrl}'` }))
  const base = ['header', 'one', 'keep-a', 'two', 'keep-b', 'three'].join('\n')
  const target = ['header', 'ONE', 'keep-a', 'TWO', 'keep-b', 'THREE'].join('\n')
  const hunks = buildAssistantEditHunks(base, target)
  assert.equal(hunks.length, 3)

  hunks[0].status = 'accepted'
  hunks[1].status = 'rejected'
  hunks[2].status = 'pending'
  const partial = applyAssistantHunks(base, hunks, ['accepted'])
  assert.equal(partial, ['header', 'ONE', 'keep-a', 'two', 'keep-b', 'three'].join('\n'))
  const remainingTarget = applyAssistantHunks(base, hunks, ['accepted', 'pending'])
  assert.equal(remainingTarget, ['header', 'ONE', 'keep-a', 'two', 'keep-b', 'THREE'].join('\n'))

  const remaining = buildAssistantEditHunks(partial, remainingTarget)
  assert.equal(remaining.length, 1)
  assert.deepEqual(remaining[0].baseLines, ['three'])
  assert.deepEqual(remaining[0].replacementLines, ['THREE'])
  remaining[0].status = 'accepted'
  assert.equal(applyAssistantHunks(partial, remaining, ['accepted']), remainingTarget)
})

test('agent repair replaces the rejected draft and exposes bounded activity', async () => {
  const store = await loadStore({
    async streamChat(_request, handlers) {
      handlers.onDelta?.('invalid draft')
      handlers.onActivity?.({ phase: 'repairing', round: 1, error_count: 2 })
      assert.equal(store.activity.value?.round, 1)
      handlers.onReplace?.('')
      assert.equal(store.messages.value.at(-1)?.content, '')
      handlers.onDelta?.('valid replacement')
      assert.equal(store.messages.value.at(-1)?.content, 'valid replacement')
      handlers.onDone?.({
        session_id: 'S', message: null,
        messages: [message(1, 'S', 'valid replacement')],
      })
      return { data: undefined, error: null }
    },
    async listChatSessions() { return { data: [], error: null } },
  })

  assert.equal(await store.send('fix'), true)
  assert.equal(store.activity.value, null)
  assert.equal(store.messages.value.at(-1)?.content, 'valid replacement')
})

test('SSE status and replace events are decoded as agent activity and replacement', async () => {
  const api = await loadAiApi([
    'event: status\ndata: {"phase":"repairing","round":1,"error_count":2}\n\n',
    'event: replace\ndata: {"content":""}\n\n',
    'event: done\ndata: {"session_id":"S","message":null,"messages":[]}\n\n',
  ])
  let activity = null
  let replacements = 0
  const result = await api.streamChat(
    { message: 'fix' },
    {
      onActivity(value) { activity = value },
      onReplace() { replacements += 1 },
    },
  )

  assert.equal(result.error, null)
  assert.deepEqual(activity, { phase: 'repairing', round: 1, error_count: 2 })
  assert.equal(replacements, 1)
})
