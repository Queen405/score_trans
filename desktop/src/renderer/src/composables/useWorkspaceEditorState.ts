import { parseJianpuPageSections } from '../utils/jianpuPageSections'
import { computed, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { emptyPlaybackHighlight, type PlaybackHighlight } from '../utils/midiSourceMap'

interface JianpuEditorHandle {
  selectRange: (
    start: number,
    end: number,
    options?: { flash?: boolean; selectText?: boolean },
  ) => boolean
  getSelectionRange: () => { start: number; end: number } | null
  flushPendingAutoTranspose: (mode?: 'save' | 'preview' | 'persist') => Promise<void>
  focus: () => void
  transposing: boolean
}

export function useWorkspaceEditorState() {
  const store = useWorkspaceStore()
  const jianpuEditorRef = ref<JianpuEditorHandle | null>(null)
  const editorTransposing = computed(() => jianpuEditorRef.value?.transposing ?? false)
  const selectedSourceId = ref('')
  const jianpuText = ref(store.currentBatchJianpuText)
  const playbackMusicxmlFileIds = computed(() => isManualJianpu.value ? [] : store.currentBatchPages
    .map((page) => page.musicxmlFileId)
    .filter(Boolean))
  const isManualJianpu = computed(() => store.currentPage?.manualJianpu === true)
  const currentNoteIndex = ref(-1)
  const currentPlaybackGroupIndex = ref(-1)
  const playbackHighlight = ref<PlaybackHighlight>(emptyPlaybackHighlight())
  const playbackPosition = ref({ tick: -1, onsetTick: -1, ppq: 480 })
  const errorLine = ref(-1)
  // 小节碰撞框记录的是源页正文内的偏移，不能套用整篇文本的偏移。
  const measurePageTexts = computed<Record<number, string>>(() => {
    const sections = parseJianpuPageSections(jianpuText.value)
    const map: Record<number, string> = {}
    for (const section of sections) {
      map[section.pageIndex] = section.body
    }
    return map
  })
  return {
    jianpuEditorRef, editorTransposing, selectedSourceId, jianpuText,
    playbackMusicxmlFileIds, isManualJianpu, currentNoteIndex, currentPlaybackGroupIndex,
    playbackHighlight, playbackPosition, errorLine, measurePageTexts,
  }
}
