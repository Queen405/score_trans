import { useRecognitionReview } from './useRecognitionReview'
import { computed, ref, watch, type Ref } from 'vue'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useSettingsStore } from '../stores/settings'
import { useWorkspaceStore } from '../stores/workspace'
import { useReviewJobs, type ReviewJob } from '../stores/reviewJobs'
import { orderMeasures, suggestions, type Suggestion } from '../utils/measureReview'
import { editUnlocked, resolveReview } from '../utils/reviewDocument'
import { noteOffsets, type ReviewCapture } from '../utils/reviewImages'
import type { SourceNoteAnchor } from '../utils/sourceAnchorSelection'

interface Options {
  text: Ref<string>
  anchors: Ref<SourceNoteAnchor[]>
  index: Ref<number>
  final: Ref<boolean>
  batch: () => number | null
  source: () => Promise<void>
  prepare: () => ReviewCapture | undefined
}

function captureJob(options: Options, page: string, keys: string[], previous?: ReviewJob) {
  const store = useWorkspaceStore()
  const musicxml_file_id = store.musicxmlFileId
  const working_musicxml = store.workingMusicxml
  if (!musicxml_file_id) throw new Error(t('convert.review.missing'))
  const document = options.text.value
  const run_id = crypto.randomUUID()
  const capture = options.prepare()
  if (!capture) throw new Error(t('convert.review.missing'))
  const measures = keys.map(key => {
    const box = capture.boxes.find(b => b.key === key)
    const offsets = box && noteOffsets(box, options.anchors.value, options.index.value)
    if (!box || !offsets?.length) throw new Error(key + ' · ' + t('convert.review.missing'))
    return { key, box, offsets }
  })
  const job: ReviewJob = {
    id: run_id, page, batch: options.batch(), text: document, paused: false, error: '',
    diff: previous?.diff ?? { items: [] },
    pending: measures.map(({ key, offsets }) => ({ key, offsets, originalOffsets: [...offsets] })),
  }
  const input = capture.crops().then(crop => ({
    run_id, document, musicxml_file_id, working_musicxml,
    measures: measures.map(({ box, offsets }) => ({
      ...crop(box), offsets, part_id: box.partId, number: box.measureNumber,
    })),
  }))
  return { job, input }
}

function reviewContext(options: Options) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const queue = useReviewJobs()
  const message = useMessage()
  const report = (error: string) => message.error(error)
  const selected = ref<string[]>([])
  const enabled = computed(() => settings.aiReviewEnabled)
  const page = computed(() => String(store.historyPageId ?? store.originalFileId))
  const key = computed(() => String(options.batch() ?? 'local-' + store.currentBatchId))
  const job = computed(() => queue.jobs.get(key.value))
  const running = computed(() => !!job.value?.pending.length && !job.value.paused)
  const paused = computed(() => !!job.value?.paused && job.value.page === page.value)
  const entries = computed(() => job.value && job.value.text === options.text.value
    ? suggestions(job.value.diff, options.text.value) ?? [] : [])
  const locked = computed(() => running.value || !!entries.value.length || !!job.value?.pending.length)

  return { queue, report, selected, page, key, job, running, enabled, locked, entries, paused }
}

type Context = ReturnType<typeof reviewContext>

function observeReview(options: Options, context: Context) {
  const store = useWorkspaceStore()
  const { queue, report, page, key, selected, enabled, running, locked, job } = context
  watch([page, key], () => { selected.value = [] })
  watch([() => store.currentBatchId, options.batch], ([id, batch], [oldId, oldBatch]) => {
    if (!batch) return
    const local = queue.jobs.get('local-' + id)
    if (local && id === oldId && !oldBatch) {
      local.batch = batch
      local.page = page.value
      queue.jobs.set(String(batch), local)
      queue.jobs.delete('local-' + id)
      queue.persist(local, report)
    }
    queue.restore(batch, store.currentBatchJianpuText, report)
    if (locked.value || job.value?.diff.items.length) options.final.value = false
  }, { immediate: true, flush: 'post' })
  watch(enabled, value => {
    if (value) return
    selected.value = []
    for (const item of queue.jobs.values()) {
      queue.stop(item)
      queue.persist(item, report)
    }
  })
  watch(options.final, value => { if (value && running.value) options.final.value = false }, { flush: 'sync' })
}

function selection(options: Options, context: Context) {
  const { selected, enabled, locked, paused, key, page, job, queue, report } = context
  const canStart = computed(() => enabled.value && (!locked.value || paused.value))
  function select(id: string, additive: boolean): void {
    if (!enabled.value || locked.value) return
    if (!additive) selected.value = [id]
    else if (selected.value.includes(id)) selected.value = selected.value.filter(k => k !== id)
    else selected.value.push(id)
  }

  const sameSource = (owner: string, source: string) => owner === key.value && source === page.value && !options.final.value
  function requestedMeasureKeys(requested?: string[]): string[] {
    return orderMeasures(requested ?? selected.value)
  }
  async function start(requestedKeys?: string[], expectedText = options.text.value) {
    if (!canStart.value) return
    const owner = key.value
    const source = page.value
    await options.source()
    if (expectedText !== options.text.value) return
    if (!sameSource(owner, source) || !canStart.value) return
    const previous = paused.value ? job.value : undefined
    const keys = previous?.pending.map(x => x.key) ?? requestedMeasureKeys(requestedKeys)
    if (!keys.length) return
    try {
      const captured = captureJob(options, source, keys, previous)
      selected.value = []
      queue.jobs.set(owner, captured.job)
      void queue.submit(queue.jobs.get(owner)!, captured.input, report)
    } catch (error) {
      report(error instanceof Error ? error.message : String(error))
    }
  }

  return { select, start }
}

function editing(options: Options, { job, queue, report, entries }: Context) {
  function update(change: (doc: ReviewJob) => boolean) {
    const doc = job.value
    if (!doc || doc.text !== options.text.value) return false
    try {
      if (!change(doc)) return false
      options.text.value = doc.text
      queue.persist(doc, report)
      return true
    } catch {
      report(t('convert.review.stale'))
      return false
    }
  }

  function resolve(line?: Suggestion[], accept = false) {
    update(doc => {
      resolveReview(doc, line ?? entries.value, accept)
      return true
    })
  }

  function edit(start: number, end: number, value: string) {
    return update(doc => editUnlocked(doc, start, end, value))
  }

  return { resolve, edit }
}

export function useMeasureReview(options: Options) {
  const context = reviewContext(options)
  observeReview(options, context)
  const { select, start } = selection(options, context)
  useRecognitionReview(options, context, start)
  const { resolve, edit } = editing(options, context)
  const { selected, page, job, running, enabled, locked, entries, paused } = context
  const pending = computed(() => job.value?.page === page.value ? job.value.pending : [])
  const current = computed(() => new Set(pending.value.filter(x => x.running).map(x => x.key)))
  const queued = computed(() => new Set(pending.value.filter(x => !x.running).map(x => x.key)))
  const attention = computed(() => job.value?.page === page.value ? job.value.attention ?? [] : [])
  const targets = computed(() => job.value?.pending.filter(x => x.running).flatMap(x => x.offsets) ?? [])

  return { attention, enabled, selected, queued, current, targets, running, paused, entries, locked, select, start, resolve, edit }
}
