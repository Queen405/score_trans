import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import { useMessage } from 'naive-ui'
import { aiApi } from '../api/ai'
import { requireData } from '../api/client'
import { t } from '../i18n'
import { useSettingsStore } from '../stores/settings'
import { useWorkspaceStore } from '../stores/workspace'
import { decideLine, orderMeasures, reviewItem, suggestions, type Suggestion, type ReviewRun } from '../utils/measureReview'
import { loadPendingReview, savePendingReview } from '../utils/pendingReview'
import { noteOffsets, type ReviewImages, type SourceMeasureBox } from '../utils/reviewImages'
import type { SourceNoteAnchor } from '../utils/sourceAnchorSelection'

interface Options {
  text: Ref<string>
  anchors: Ref<SourceNoteAnchor[]>
  index: Ref<number>
  final: Ref<boolean>
  batch: () => number | null
  source: () => Promise<void>
  prepare: (key: string) => { box: SourceMeasureBox; crop: () => Promise<ReviewImages> } | undefined
}

function reviewState(text: Ref<string>) {
  const store = useWorkspaceStore()
  const selected = ref<string[]>([])
  const settings = useSettingsStore()
  const enabled = computed(() => settings.aiReviewEnabled)
  const inFlight = ref(new Map<string, number[]>())
  const current = computed(() => new Set(inFlight.value.keys()))
  const ordered = computed(() => orderMeasures(selected.value))
  const offsets = computed(() => [...inFlight.value.values()].flat())
  const active = ref<ReviewRun>()
  const running = ref(false)
  const queued = computed(() => {
    const keys = ordered.value
    return new Set(running.value ? keys.filter(key => !current.value.has(key)) : [])
  })
  const expected = ref('')
  const entries = computed(() => active.value && expected.value === text.value
    ? suggestions(active.value, text.value) ?? [] : [])
  const locked = computed(() => running.value || !!entries.value.length)
  const page = computed(() => String(store.historyPageId ?? store.originalFileId))
  const controller = ref<AbortController>()

  return { enabled, inFlight, selected, ordered, queued, current, offsets, active, running, expected, entries, locked, page, controller }
}

type State = ReturnType<typeof reviewState>

function usePendingReview(options: Options, state: State, cancel: () => void) {
  const { active } = state
  const store = useWorkspaceStore()
  const message = useMessage()
  function persist(batch = options.batch()) {
    if (!batch || !active.value) return
    try {
      savePendingReview(batch, state.expected.value, active.value)
    } catch {
      message.warning(t('convert.review.storage'))
    }
  }
  watch([() => store.currentBatchId, options.batch], ([id, batch], [previous, oldBatch]) => {
    if (id && id === previous && !oldBatch && batch && active.value) {
      persist(batch)
      return
    }
    cancel()
    if (!batch) return
    try {
      const text = store.currentBatchJianpuText
      const restored = loadPendingReview(batch, text)
      if (!restored) return
      state.expected.value = text
      active.value = restored
      options.final.value = false
    } catch {
      message.warning(t('convert.review.storage'))
    }
  }, { immediate: true, flush: 'post' })
  return persist
}

function useReviewLifecycle(options: Options, state: State) {
  const { selected, inFlight, active, running, page, controller } = state
  function cancel(): void {
    controller.value?.abort()
    running.value = false
    inFlight.value.clear()
    selected.value = []
    active.value = undefined
  }
  const persist = usePendingReview(options, state, cancel)
  watch(page, () => {
    if (running.value) cancel()
    else selected.value = []
  })
  watch(state.enabled, enabled => {
    if (enabled) return
    controller.value?.abort()
    inFlight.value.clear()
    running.value = false
    selected.value = []
  })
  onUnmounted(cancel)
  watch(options.final, value => { if (value && running.value) options.final.value = false }, { flush: 'sync' })
  return persist
}

function useMeasureInspector(options: Options, state: State) {
  const { expected } = state
  const { text } = options
  const store = useWorkspaceStore()

  async function inspect(key: string, document: string, anchors: SourceNoteAnchor[], signal: AbortSignal) {
    const images = options.prepare(key)
    signal.throwIfAborted()
    if (!images || !store.musicxmlFileId) throw new Error(t('convert.review.missing'))
    const { box } = images
    const offsets = noteOffsets(box, anchors, options.index.value)
    if (!offsets.length) throw new Error(t('convert.review.missing'))
    state.inFlight.value.set(key, offsets)
    const { original_png, overlay_png } = await images.crop()
    signal.throwIfAborted()
    const response = await requireData(aiApi.reviewMeasure({
      original_png, overlay_png, document, offsets, musicxml_file_id: store.musicxmlFileId,
      working_musicxml: store.workingMusicxml,
      part_id: box.partId, number: box.measureNumber,
    }, signal))
    signal.throwIfAborted()
    if (text.value !== expected.value || response.some(row => !document.startsWith(row.original_text, row.start))) {
      throw new Error(t('convert.review.stale'))
    }
    return response.map(reviewItem)
  }

  return inspect
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : String(error)
}

async function runReviewWorkers(
  ordered: string[], limit: number, controller: AbortController, inspect: (key: string) => Promise<void>,
) {
  const keys = ordered.values()
  const { signal } = controller
  async function worker() {
    for (const key of keys) {
      signal.throwIfAborted()
      try {
        await inspect(key)
      } catch (error) {
        if (!signal.aborted) controller.abort(new Error([key, errorText(error)].join(' · ')))
        throw signal.reason
      }
    }
  }
  await Promise.all(Array.from({ length: Math.min(limit, ordered.length) }, worker))
}

function useSelectionProcessor(options: Options, state: State, persist: () => void) {
  const { active, expected, inFlight, selected } = state
  const settings = useSettingsStore()
  const inspect = useMeasureInspector(options, state)
  return async function processSelection(controller: AbortController): Promise<void> {
    const { signal } = controller
    const document = options.text.value
    expected.value = document
    const anchors = options.anchors.value
    active.value = { items: [] }
    const run = active.value
    await runReviewWorkers(state.ordered.value, settings.aiReviewConcurrency, controller, async key => {
      const items = await inspect(key, document, anchors, signal)
      signal.throwIfAborted()
      if (!suggestions({ items: [...run.items, ...items] }, expected.value)) {
        throw new Error(t('convert.review.stale'))
      }
      run.items.push(...items)
      persist()
      selected.value = selected.value.filter(id => id !== key)
      inFlight.value.delete(key)
    })
  }
}

function useReviewQueue(options: Options, state: State, persist: () => void) {
  const { selected, inFlight, running, locked, controller } = state
  const { final } = options
  const message = useMessage()
  const processSelection = useSelectionProcessor(options, state, persist)

  async function start(): Promise<void> {
    if (!state.enabled.value || locked.value || !selected.value.length) return
    running.value = true
    const task = new AbortController()
    controller.value = task
    const { signal } = task
    try {
      await options.source()
      if (signal.aborted || final.value) return
      await processSelection(task)
    } catch (error) {
      if (!running.value || controller.value !== task) return
      message.error([t('convert.review.error'), errorText(error)].join(' · '))
    } finally {
      if (controller.value === task) {
        running.value = false
        inFlight.value.clear()
      }
    }
  }

  return start
}

export function useMeasureReview(options: Options) {
  const { text } = options
  const state = reviewState(text)
  const { selected, current, offsets, active, running, expected, entries, locked } = state
  const persist = useReviewLifecycle(options, state)
  const start = useReviewQueue(options, state, persist)
  const message = useMessage()

  function select(key: string, additive: boolean): void {
    if (!state.enabled.value || running.value) return
    if (!additive) selected.value = [key]
    else if (selected.value.includes(key)) selected.value = selected.value.filter(k => k !== key)
    else selected.value.push(key)
  }

  function resolve(line?: Suggestion[], accept = false): void {
    const run = active.value
    if (!run || text.value !== expected.value) return
    try {
      expected.value = decideLine(run, text.value, line ?? entries.value, accept)
      text.value = expected.value
      persist()
    } catch {
      message.error(t('convert.review.stale'))
    }
  }

  const targets = computed(() => offsets.value.map(offset => {
    let position = offset
    for (const item of active.value?.items ?? []) {
      if (item.start >= offset) continue
      for (const c of item.changes) if (c.accepted) position += c.after.length - c.before.length
    }
    return position
  }))
  return { enabled: state.enabled, selected, queued: state.queued, current, targets, running, entries, locked, select, start, resolve }
}
