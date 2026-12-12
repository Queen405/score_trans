export interface ServerEvent<T> {
  event: string
  data: T
}

function decodeBlock<T>(block: string): ServerEvent<T> | null {
  let event = 'message'
  const lines: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''))
  }
  if (!lines.length) return null
  const data: unknown = JSON.parse(lines.join('\n'))
  return data && typeof data === 'object' ? { event, data: data as T } : null
}

function deliverFrames<T>(
  frames: string[], signal: AbortSignal | undefined, receive: (frame: ServerEvent<T>) => void,
): void {
  for (const frame of frames) {
    if (signal?.aborted) return
    const parsed = decodeBlock<T>(frame)
    if (parsed) receive(parsed)
  }
}

/**
 * 服务端事件按空行分隔。一次读取可能在汉字或 CRLF 的中间结束，
 * 所以解码器和未完成的事件都属于本次连接。心跳只刷新超时，不触发业务回调。
 */
export async function readServerEvents<T>(
  body: ReadableStream<Uint8Array>,
  signal: AbortSignal | undefined,
  receive: (frame: ServerEvent<T>) => void,
  onActivity?: () => void,
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  const cancel = () => { void reader.cancel().catch(() => {}) }
  signal?.addEventListener('abort', cancel, { once: true })
  try {
    while (!signal?.aborted) {
      const { done, value } = await reader.read()
      if (signal?.aborted) return
      if (!done) onActivity?.()
      const frames = (pending + decoder.decode(value, { stream: !done })).split(/\r?\n\r?\n/)
      pending = done ? '' : frames.pop() ?? ''
      deliverFrames(frames, signal, receive)
      if (done) return
    }
  } finally {
    signal?.removeEventListener('abort', cancel)
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

interface StreamOptions<T> {
  signal?: AbortSignal
  idleMs?: number
  open: (signal: AbortSignal) => Promise<ReadableStream<Uint8Array>>
  connected?: () => void
  receive: (event: ServerEvent<T>) => void
}

/** 空闲计时覆盖建立连接和后续读取。心跳可续期，不改变任务状态。 */
export async function consumeStream<T>(options: StreamOptions<T>): Promise<void> {
  const watchdog = new AbortController()
  const signal = options.signal
    ? AbortSignal.any([options.signal, watchdog.signal])
    : watchdog.signal
  let timer: ReturnType<typeof setTimeout> | undefined
  const renew = () => {
    if (!options.idleMs) return
    clearTimeout(timer)
    timer = setTimeout(() => watchdog.abort(), options.idleMs)
  }
  try {
    renew()
    const body = await options.open(signal)
    if (signal.aborted) {
      await body.cancel().catch(() => {})
      return
    }
    options.connected?.()
    await readServerEvents<T>(body, signal, options.receive, renew)
  } finally {
    clearTimeout(timer)
    watchdog.abort()
  }
}
