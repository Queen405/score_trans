import { computed, onUnmounted, ref, watch, type Ref } from 'vue'
import { useMessage } from 'naive-ui'
import { aiApi } from '../api/ai'
import { requireData } from '../api/client'
import { t } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'
import { decideLine, orderMeasures, reviewItem, suggestions, type Suggestion, type ReviewRun } from '../utils/measureReview'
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
  const current = ref('')
  const ordered = computed(() => orderMeasures(selected.value))
  const offsets = ref<number[]>([])
  const active = ref<ReviewRun>()
  const running = ref(false)
  const queued = computed(() => {
    const keys = ordered.value
    return new Set(running.value ? keys.slice(keys.indexOf(current.value) + 1) : [])
  })
  const expected = ref('')
  const entries = computed(() => active.value && expected.value === text.value
    ? suggestions(active.value, text.value) ?? [] : [])
  const locked = computed(() => running.value || !!entries.value.length)
  const page = computed(() => String(store.historyPageId ?? store.originalFileId))
  const controller = ref<AbortController>()

  return { selected, ordered, queued, current, offsets, active, running, expected, entries, locked, page, controller }
}

type State = ReturnType<typeof reviewState>

function useReviewLifecycle(options: Options, state: State) {
  const { selected, current, offsets, active, running, page, controller } = state
  function cancel(): void {
    controller.value?.abort()
    running.value = false
    current.value = ''
    offsets.value = []
    selected.value = []
    active.value = undefined
  }
  watch([options.batch, page], cancel)
  onUnmounted(cancel)
  watch(options.final, value => { if (value && running.value) options.final.value = false }, { flush: 'sync' })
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
    state.offsets.value = offsets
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

function useSelectionProcessor(options: Options, state: State) {
  const { current, active, expected } = state
  const inspect = useMeasureInspector(options, state)
  return async function processSelection(signal: AbortSignal): Promise<void> {
    const document = options.text.value
    expected.value = document
    const anchors = options.anchors.value
    active.value = { items: [] }
    const run = active.value
    for (const key of state.ordered.value) {
      signal.throwIfAborted()
      current.value = key
      const items = await inspect(key, document, anchors, signal)
      signal.throwIfAborted()
      if (!suggestions({ ...run, items: [...run.items, ...items] }, expected.value)) {
        throw new Error(t('convert.review.stale'))
      }
      run.items.push(...items)
    }
  }
}

function useReviewQueue(options: Options, state: State) {
  const { selected, current, running, locked, controller } = state
  const { final } = options
  const message = useMessage()
  const processSelection = useSelectionProcessor(options, state)

  async function start(): Promise<void> {
    if (locked.value || !selected.value.length) return
    running.value = true
    controller.value = new AbortController()
    const { signal } = controller.value
    try {
      await options.source()
      if (signal.aborted || final.value) return
      await processSelection(signal)
    } catch (error) {
      if (signal.aborted) return
      message.error([t('convert.review.error'), current.value, error instanceof Error ? error.message : String(error)].join(' · '))
    } finally {
      if (!signal.aborted) {
        running.value = false
        current.value = ''
        state.offsets.value = []
      }
    }
  }

  return start
}

export function useMeasureReview(options: Options) {
  const { text } = options
  const state = reviewState(text)
  const { selected, current, offsets, active, running, expected, entries, locked } = state
  useReviewLifecycle(options, state)
  const start = useReviewQueue(options, state)
  const message = useMessage()

  function select(key: string, additive: boolean): void {
    if (running.value) return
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
  return { selected, queued: state.queued, current, targets, running, entries, locked, select, start, resolve }
}
