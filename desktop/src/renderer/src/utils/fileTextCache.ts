type TextLoader = (fileId: string) => Promise<string>
type Waiter = (fileId: string, signal?: AbortSignal) => Promise<string>

function waitWithAbort<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise
  if (signal.aborted) return Promise.reject(new DOMException('Aborted', 'AbortError'))
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(new DOMException('Aborted', 'AbortError'))
    signal.addEventListener('abort', onAbort, { once: true })
    promise.then(resolve, reject).finally(() => {
      signal.removeEventListener('abort', onAbort)
    })
  })
}

export function createFileTextCache(
  loader: TextLoader,
  capacity = 32,
  // UTF-16 内容按每个编码单元两字节估算，独立于文件条数限制。
  maxBytes = 16 * 1024 * 1024,
): Waiter {
  if (!Number.isInteger(capacity) || capacity < 1) {
    throw new RangeError('Cache capacity must be a positive integer')
  }
  if (!Number.isSafeInteger(maxBytes) || maxBytes < 0) {
    throw new RangeError('Cache byte budget must be a non-negative integer')
  }
  const values = new Map<string, string>()
  const pending = new Map<string, Promise<string>>()

  return (fileId, signal) => {
    const cached = values.get(fileId)
    if (cached !== undefined) {
      values.delete(fileId)
      values.set(fileId, cached)
      return waitWithAbort(Promise.resolve(cached), signal)
    }
    let request = pending.get(fileId)
    if (!request) {
      request = loader(fileId)
      pending.set(fileId, request)
      request.then((text) => {
        pending.delete(fileId)
        retain(values, capacity, maxBytes, fileId, text)
      }, () => {
        pending.delete(fileId)
      })
    }
    return waitWithAbort(request, signal)
  }
}

function retain(values: Map<string, string>, capacity: number, maxBytes: number, fileId: string, text: string): void {
  if (text.length * 2 > maxBytes) return
  values.set(fileId, text)
  let bytes = 0
  for (const value of values.values()) bytes += value.length * 2
  for (const [id, value] of values) {
    if (values.size <= capacity && bytes <= maxBytes) break
    values.delete(id)
    bytes -= value.length * 2
  }
}
