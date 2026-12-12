import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { ApiError, getFileURL, requireData } from '../api/client'
import { exportApi } from '../api/export'
import { t, present } from '../i18n'
import { notice, errorNotice } from '../i18n/notice'
import type { ExportMidiRequest, MutedPlaybackLane } from '../models/types'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { playbackTextHash } from '../utils/midiSourceMap'
import { buildPlayerLoadId, type PlayerLoadSource } from '../utils/playerLoadId'
import type { usePlayer } from './usePlayer'

type Source = PlayerLoadSource & { sessionKey?: string | null }
type Player = ReturnType<typeof usePlayer>

function useMidiFeedback(player: Player) {
  const logStore = useLogStore()
  const message = useMessage()

  function reportError(error: unknown): void {
    player.unload()
    const detail = errorNotice(error)
    if (detail.key === 'diagnostic.endingMismatch') {
      // 该结构错误已在语法诊断面板中报告，避免重复写运行日志或弹窗。
      return
    }
    if (error instanceof ApiError && error.code === 'no_playable_notes') {
      message.warning(t('components.jianpuPlayer.noPlayableNotes'))
      return
    }
    if (error instanceof ApiError && error.code === 'jianpu_syntax') {
      const msg = notice('components.jianpuPlayer.syntaxErrorCannotGenerate', { detail })
      logStore.addError(msg)
      message.error(present(msg))
      return
    }
    const msg = notice('components.jianpuPlayer.midiLoadFailed', { detail })
    logStore.addError(msg)
    message.error(present(msg))
  }

  function warnMuted(mutedLanes: MutedPlaybackLane[]): void {
    if (mutedLanes.length) {
      const locations = mutedLanes.map((lane) => ({ key: 'components.jianpuPlayer.mutedLane', params: {
        page: lane.page, part: lane.part, name: lane.part_name ? ` (${lane.part_name})` : '',
        measure: lane.measure, lane: lane.lane,
      } }))
      const msg = notice('components.jianpuPlayer.mutedPlayback', { locations })
      logStore.addLog(msg, 'warn')
      message.warning(present(msg))
    }
  }
  return { reportError, warnMuted }
}

async function generateMidi(props: Source, targetKey: ExportMidiRequest['target_key']) {
  const filename = 'player.mid'
  if (props.jianpuText?.trim()) {
    const result = await requireData(exportApi.exportMidiText({
      jianpu_text: props.jianpuText, filename, playback_preview: true,
      title: t('components.jianpuPlayer.midiTitle'),
    }))
    return { id: result.file_id, muted: result.muted_lanes ?? [] }
  }
  if (!props.musicxmlFileIds?.length) return
  const result = await requireData(exportApi.exportMidi({
    musicxml_file_ids: [...props.musicxmlFileIds], filename, target_key: targetKey,
  }))
  return { id: result.file_id, muted: [] }
}

function useMidiSource(props: Source, player: Player, reportError: (error: unknown) => void) {
  const settings = useSettingsStore()
  let generation = 0
  let pending: Promise<void> | undefined
  let muted: MutedPlaybackLane[] = []

  async function prepare(current: number): Promise<void> {
    const text = props.jianpuText
    try {
      const result = await generateMidi(props, settings.targetKey)
      if (!result) return
      if (current !== generation) return
      const hash = text?.trim() ? await playbackTextHash(text) : undefined
      if (current !== generation) return
      await player.loadMidi(getFileURL(result.id), hash)
      if (current !== generation) return
      if (player.error.value) throw new Error(player.error.value)
      muted = result.muted
    } catch (error) {
      if (current === generation) reportError(error)
    }
  }

  return {
    load() {
      const active = generation
      return pending ??= prepare(active).finally(() => {
        if (generation === active) pending = undefined
      })
    },
    reset: () => { generation++; pending = undefined; muted = [] },
    generation: () => generation,
    muted: () => muted,
  }
}

export function useMidiPreview(props: Source, player: Player) {
  const { reportError, warnMuted } = useMidiFeedback(player)
  const source = useMidiSource(props, player, reportError)
  const isGenerating = ref(false)
  const sourceId = computed(() => buildPlayerLoadId(props))

  onMounted(() => { void source.load() })
  onScopeDispose(source.reset)
  watch([sourceId, () => props.sessionKey, () => props.jianpuText],
    ([id, session, text], [oldId, oldSession, oldText]) => {
      if (id === oldId && session === oldSession) return
      source.reset()
      player.unload()
      isGenerating.value = false
      if (session !== oldSession && oldSession !== undefined) player.setRate(1)
      // 输入期间只失效旧 MIDI。即使原谱也有变化，仍等用户再次点击播放。
      if (text === oldText) void source.load()
    })

  async function togglePlay(): Promise<void> {
    if (player.isPlaying.value) return player.pause()
    if (isGenerating.value) return
    if (!player.isReady.value) {
      const generation = source.generation()
      isGenerating.value = true
      await source.load()
      if (generation !== source.generation()) return
      isGenerating.value = false
      if (!player.isReady.value) return
    }
    warnMuted(source.muted())
    await player.play()
  }

  return { isGenerating, togglePlay }
}
