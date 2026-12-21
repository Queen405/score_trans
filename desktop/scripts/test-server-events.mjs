import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const { readServerEvents } = createLoader()('api/sse.ts')

function stream(text, close = true) {
  return new ReadableStream({
    start(controller) {
      // 每次只发送一个字节，覆盖 UTF-8 字符、字段名和换行之间的所有边界。
      for (const byte of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(byte))
      if (close) controller.close()
    },
  })
}

test('SSE handles comments, mixed newlines, multiline JSON and the final frame', async () => {
  const body = stream(':ping\r\n\r\nevent: delta\r\ndata: {\r\ndata: "content":"音符"}\r\n\r\ndata:{"id":2}')
  const frames = []
  await readServerEvents(body, undefined, frame => frames.push(frame))
  assert.deepEqual(frames, [
    { event: 'delta', data: { content: '音符' } },
    { event: 'message', data: { id: 2 } },
  ])
  assert.equal(body.locked, false)
})

test('SSE abort releases an idle stream and suppresses later callbacks', async () => {
  const controller = new AbortController()
  const body = stream('', false)
  const done = readServerEvents(body, controller.signal, () => assert.fail())
  controller.abort()
  await done
  assert.equal(body.locked, false)
})

test('SSE malformed JSON and failing consumers both release the stream', async () => {
  for (const payload of ['{', '{}']) {
    const body = stream('data: ' + payload + '\n\n', false)
    await assert.rejects(readServerEvents(body, undefined, () => { throw new Error('stop') }))
    assert.equal(body.locked, false)
  }
})

test('recognition stream returns the API error tuple on disconnect', async () => {
  const load = createLoader({
    './client': {
      getBaseURL: () => '',
      authenticatedFetch: async () => ({ ok: false }),
      toApiResult: promise => promise.catch(error => ({ error, data: null })),
    },
  })
  const { recognitionApi } = load('api/recognition.ts')
  const result = await recognitionApi.stream(0, new AbortController().signal, () => assert.fail())
  assert.equal(result.data, null)
  assert.match(result.error.message, /stream unavailable/)
})

test('closing a timed stream releases the reader without aborting the caller', async () => {
  const { consumeStream } = createLoader()('api/sse.ts')
  const caller = new AbortController()
  const body = stream('', false)
  await consumeStream({
    signal: caller.signal, idleMs: 20,
    open: async () => body, receive: () => assert.fail(),
  })
  assert.equal(body.locked, false)
  assert.equal(caller.signal.aborted, false)
})

test('chat delivers events in order and distinguishes cancellation from a network error', async () => {
  const frames = [
    ['session', { session_id: 's' }], ['delta', { content: '音' }], ['done', { session_id: 's' }],
  ]
  const { apiClientUrl } = await import('./lib/i18n-stub.mjs')
  const client = await import(apiClientUrl)
  let connected = true
  const { aiApi } = createLoader({
    './client': {
      ...client,
      authenticatedFetch: async () => {
        if (!connected) throw new Error('offline')
        return { ok: true, body: stream(frames.map(([name, data]) =>
          'event: ' + name + '\ndata: ' + JSON.stringify(data) + '\n\n').join('')) }
      },
    },
  })('api/ai.ts')
  const events = []
  const result = await aiApi.streamChat({}, {
    onSession: id => events.push(id), onDelta: text => events.push(text),
    onDone: response => events.push(response.session_id),
  })
  assert.equal(result.error, null)
  assert.deepEqual(events, ['s', '音', 's'])
  connected = false
  assert.ok((await aiApi.streamChat({}, {})).error)
  assert.equal((await aiApi.streamChat({}, {}, AbortSignal.abort())).error, null)
})

test('cancellation in the first frame stops remaining events in the same chunk', async () => {
  const controller = new AbortController()
  const events = []
  const body = stream('data: {"n":1}\n\ndata: {"n":2}\n\n')
  await readServerEvents(body, controller.signal, frame => {
    events.push(frame.data.n)
    controller.abort()
  })
  assert.deepEqual(events, [1])
  assert.equal(body.locked, false)
})
