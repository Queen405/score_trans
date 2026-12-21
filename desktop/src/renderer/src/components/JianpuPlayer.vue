<template>
  <div
    v-if="visible"
    class="jianpu-player"
  >
    <div class="player-left">
      <button
        class="player-btn"
        type="button"
        :disabled="isGenerating || player.isLoading.value"
        :title="isGenerating ? t('components.jianpuPlayer.generatingMidi') : player.isLoading.value ? t('components.jianpuPlayer.loadingAudio') : player.isPlaying.value ? t('common.action.pause') : t('common.action.play')"
        @click="togglePlay"
      >
        <svg
          v-if="isGenerating || player.isLoading.value"
          class="spin"
          viewBox="0 0 24 24"
          fill="currentColor"
        ><path d="M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46C19.54 15.03 20 13.57 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 0-1.01.25-1.97.7-2.8L5.24 7.74C4.46 8.97 4 10.43 4 12c0 4.42 3.58 8 8 8v3l4-4-4-4v3z" /></svg>
        <svg
          v-else-if="!player.isPlaying.value"
          viewBox="0 0 24 24"
          fill="currentColor"
        ><path d="M8 5v14l11-7z" /></svg>
        <svg
          v-else
          viewBox="0 0 24 24"
          fill="currentColor"
        ><path d="M6 19h4V5H6v14zm8-14v14h4V5h-4z" /></svg>
      </button>
      <button
        class="player-btn"
        type="button"
        :disabled="!player.isReady.value"
        :title="t('common.action.stop')"
        @click="stopPlayback"
      >
        <svg
          viewBox="0 0 24 24"
          fill="currentColor"
        ><rect
          x="6"
          y="6"
          width="12"
          height="12"
        /></svg>
      </button>
      <span
        v-if="player.isReady.value && !player.sourceMapReady.value"
        class="player-time"
      >{{ t('components.jianpuPlayer.noSourceMap') }}</span>
      <span class="player-time">{{ player.currentTimeFormatted.value }} / {{ player.durationFormatted.value }}</span>
    </div>

    <div class="player-center">
      <div
        class="progress-bar"
        @mousedown="onProgressDown"
      >
        <div
          ref="progressRef"
          class="progress-track"
        >
          <div
            class="progress-fill"
            :style="{ width: `${player.progress.value * 100}%` }"
          >
            <div class="progress-thumb" />
          </div>
        </div>
      </div>
    </div>

    <div class="player-right">
      <div
        class="tempo-control"
        :title="t('components.jianpuPlayer.tempo')"
      >
        <svg
          class="tempo-icon"
          viewBox="0 0 24 24"
          fill="currentColor"
        ><path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm-.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67V7z" /></svg>
        <n-select
          :value="player.rate.value"
          :options="rateOptions"
          size="tiny"
          style="width: 64px"
          :consistent-menu-width="false"
          :aria-label="t('components.jianpuPlayer.playbackRate')"
          @update:value="handleRateChange"
        />
      </div>
      <div
        class="volume-control"
        :title="t('components.jianpuPlayer.volume')"
      >
        <button
          class="player-btn-sm"
          type="button"
          :aria-label="t('components.jianpuPlayer.volume')"
          :aria-pressed="isMuted"
          @click="toggleMute"
        >
          <svg
            v-if="isMuted || volumeRatio <= 0"
            viewBox="0 0 24 24"
            fill="currentColor"
          ><path d="M16.5 12c0-1.77-1.02-3.29-2.5-4.03v2.21l2.45 2.45c.03-.2.05-.41.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51A8.796 8.796 0 0021 12c0-4.28-2.99-7.86-7-8.77v2.06c2.89.86 5 3.54 5 6.71zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06a8.99 8.99 0 003.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z" /></svg>
          <svg
            v-else-if="volumeRatio < 0.5"
            viewBox="0 0 24 24"
            fill="currentColor"
          ><path d="M18.5 12c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM5 9v6h4l5 5V4L9 9H5z" /></svg>
          <svg
            v-else
            viewBox="0 0 24 24"
            fill="currentColor"
          ><path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z" /></svg>
        </button>
        <n-slider
          :value="volumeRatio"
          :min="0"
          :max="1"
          :step="0.01"
          style="width: 80px"
          :tooltip="false"
          :theme-overrides="{ railHeight: '3px', handleSize: '10px' }"
          @update:value="handleVolumeChange"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { NSelect, NSlider } from 'naive-ui'
import { useMidiPreview } from '../composables/useMidiPreview'
import { t } from '../i18n'
import { usePlayer } from '../composables/usePlayer'
import {
  loadPlayerVolume,
  savePlayerVolume,
} from '../utils/playerPreferences'
import { playerVolumeDbToRatio } from '../utils/playerVolume'
import { PLAYBACK_RATES } from '../utils/jianpuPlayback'
import type { PlaybackHighlight } from '../utils/midiSourceMap'


const props = defineProps<{
  /** MusicXML file ID (used to generate MIDI on demand) */
  musicxmlFileIds?: readonly string[]
  /** Jianpu text (alternative to MusicXML for MIDI generation) */
  jianpuText?: string
  /** Recognition batch identity; a new batch resets playback to 1x. */
  sessionKey?: string | null
}>()

const emit = defineEmits<{
  'update:playbackHighlight': [highlight: PlaybackHighlight]
  'update:currentNoteIndex': [index: number]
  'update:playbackGroupIndex': [index: number]
  'update:playbackPosition': [position: { tick: number; onsetTick: number; ppq: number }]
}>()

const player = usePlayer()
const progressRef = ref<HTMLElement>()
const visible = computed(() => !!props.musicxmlFileIds?.length || !!props.jianpuText?.trim())
const rateOptions = PLAYBACK_RATES.map((rate) => ({ label: `${rate}x`, value: rate }))

const volumeRatio = computed(() => playerVolumeDbToRatio(player.volume.value))

const initialVolumeRatio = loadPlayerVolume()
const isMuted = ref(initialVolumeRatio === 0)
let lastVolumeRatio = initialVolumeRatio > 0 ? initialVolumeRatio : 0.8

const { isGenerating, togglePlay } = useMidiPreview(props, player)

function stopPlayback(): void {
  player.stop()
}

function handleRateChange(value: number): void {
  player.setRate(value)
}

function handleVolumeChange(value: number): void {
  isMuted.value = value === 0
  if (value > 0) lastVolumeRatio = value
  player.setVolumeRatio(value)
  savePlayerVolume(value)
}

function toggleMute(): void {
  if (isMuted.value) {
    isMuted.value = false
    player.setVolumeRatio(lastVolumeRatio)
    savePlayerVolume(lastVolumeRatio)
  } else {
    isMuted.value = true
    lastVolumeRatio = volumeRatio.value
    player.setVolumeDb(-Infinity)
  }
}

// Progress bar dragging
let dragging = false

function onProgressDown(event: MouseEvent): void {
  if (!player.isReady.value) return
  dragging = true
  updateProgressFromMouse(event)
  document.addEventListener('mousemove', onProgressMove)
  document.addEventListener('mouseup', onProgressUp)
  document.body.style.userSelect = 'none'
}

function onProgressMove(event: MouseEvent): void {
  if (dragging) updateProgressFromMouse(event)
}

function onProgressUp(): void {
  dragging = false
  document.removeEventListener('mousemove', onProgressMove)
  document.removeEventListener('mouseup', onProgressUp)
  document.body.style.userSelect = ''
}

function updateProgressFromMouse(event: MouseEvent): void {
  const el = progressRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width))
  player.seekTo(ratio)
}

onMounted(() => {
  player.setVolumeRatio(initialVolumeRatio)
})

onUnmounted(() => {
  onProgressUp()
})

watch(player.playbackHighlight, (highlight) => {
  emit('update:playbackHighlight', highlight)
}, { immediate: true })

watch(player.playbackPosition, (position) => {
  emit('update:playbackPosition', position)
}, { immediate: true })

watch(player.currentPlaybackGroupIndex, (index) => {
  emit('update:currentNoteIndex', index)
  emit('update:playbackGroupIndex', index)
}, { immediate: true })

</script>

<style scoped>
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.spin {
  animation: spin 1s linear infinite;
}
.jianpu-player {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 12px;
  background: var(--bg-elevated, #fff);
  border-top: 1px solid var(--border, #e9ecef);
  height: 38px;
  flex-shrink: 0;
}

.player-left {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.player-btn {
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 3px;
  background: transparent;
  color: var(--text-primary, #212529);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  transition: background 0.15s, color 0.15s;
}

.player-btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--text-primary) 8%, transparent);
}

.player-btn:disabled {
  opacity: 0.35;
  cursor: default;
}

.player-btn svg {
  width: 17px;
  height: 17px;
}

.player-btn:focus-visible,
.player-btn-sm:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: -1px;
}

.player-time {
  font-size: 12px;
  color: var(--text-secondary, #616161);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  min-width: 74px;
}

.player-center {
  flex: 1;
  display: flex;
  align-items: center;
  min-width: 0;
}

.progress-bar {
  width: 100%;
  height: 24px;
  display: flex;
  align-items: center;
  cursor: pointer;
  padding: 0 4px;
}

.progress-track {
  position: relative;
  width: 100%;
  height: 3px;
  background: color-mix(in srgb, var(--text-primary) 15%, transparent);
  border-radius: 2px;
}

.progress-fill {
  position: absolute;
  left: 0;
  top: 0;
  height: 100%;
  background: var(--accent);
  border-radius: 2px;
}

.progress-thumb {
  position: absolute;
  top: 50%;
  right: 0;
  width: 9px;
  height: 9px;
  background: var(--accent);
  border-radius: 50%;
  transform: translate(50%, -50%);
  opacity: 0;
  transition: opacity 0.15s;
}

.progress-bar:hover .progress-thumb {
  opacity: 1;
}

.player-right {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.tempo-control {
  display: flex;
  align-items: center;
  gap: 4px;
}

.tempo-icon {
  width: 16px;
  height: 16px;
  color: var(--text-2, #868e96);
  flex-shrink: 0;
}

.player-btn-sm {
  width: 22px;
  height: 22px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--text-2, #868e96);
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0;
  transition: background 0.15s, color 0.15s;
}

.player-btn-sm:hover {
  background: var(--hover-color, rgba(0,0,0,0.06));
  color: var(--text-1, #212529);
}

.player-btn-sm svg {
  width: 14px;
  height: 14px;
}

.volume-control {
  display: flex;
  align-items: center;
  gap: 4px;
}

/* Dark theme adjustments */
.theme-dark .player-btn:hover:not(:disabled) {
  background: rgba(255,255,255,0.08);
}

.theme-dark .player-btn-sm:hover {
  background: rgba(255,255,255,0.08);
}
</style>
