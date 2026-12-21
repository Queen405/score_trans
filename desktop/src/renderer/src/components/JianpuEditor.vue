<template>
  <div class="editor-shell">
    <div
      v-if="showPageSummary || $slots['toolbar-actions']"
      class="editor-pages"
    >
      <editor-page-navigator
        v-if="showPageSummary"
        :pages="numbering.pages"
        :index="currentPageIndex"
        @jump="scrollToPage"
      />
      <div class="editor-page-actions">
        <slot name="toolbar-actions" />
        <div
          v-if="showPageSummary"
          class="editor-initial-measure-group"
          :title="t('components.jianpuEditor.initialMeasureLabel')"
        >
          <span class="editor-initial-measure-label">{{ t('components.jianpuEditor.initialMeasureLabel') }}</span>
          <n-input-number
            v-model:value="initialMeasureNumberModel"
            class="editor-initial-measure-number"
            size="tiny"
            :min="1"
            :precision="0"
            :disabled="readOnly"
            :show-button="false"
            :placeholder="t('components.jianpuEditor.initialMeasurePlaceholder')"
            :aria-label="t('components.jianpuEditor.firstPageMeasureAria')"
          />
        </div>
      </div>
    </div>
    <div
      v-if="$slots.review"
      class="editor-body"
    >
      <slot
        name="review"
        :labels="numbering.labels"
        :highlight="syntaxHighlight"
        :editor="textareaRef"
      />
    </div>
    <div
      v-show="!$slots.review"
      class="editor-body"
    >
      <div
        ref="gutterRef"
        class="editor-gutter"
      >
        <div
          v-for="(label, i) in numbering.labels"
          :key="i"
          class="editor-gutter-line"
          :class="{
            'has-number': !!label && !label.startsWith('P'),
            'page-marker': label.startsWith('P'),
          }"
        >
          {{ label }}
        </div>
      </div>
      <div
        class="editor-main"
        :class="{ 'is-transposing': transposing }"
      >
        <div
          v-if="syntaxHighlight || syntaxDiagnostics.length || ctrlHoverOffset !== null"
          class="editor-highlight"
          aria-hidden="true"
        >
          <div
            class="editor-highlight-content"
            :style="highlightScrollStyle"
          >
            <div
              v-for="(line, lineIndex) in highlightedLines"
              :key="lineIndex"
              class="editor-highlight-line"
            >
              <span
                v-for="(token, tokenIndex) in line"
                :key="tokenIndex"
                :class="[
                  `token-${token.type}`,
                  {
                    'syntax-error-token': token.syntaxError,
                    'syntax-warning-token': token.syntaxWarning,
                    'active-diagnostic': token.activeDiagnostic,
                    'source-note-link-hover': token.sourceNoteLinkHover,
                  },
                ]"
              >{{ token.text }}</span>
            </div>
          </div>
        </div>
        <textarea
          ref="textareaRef"
          :value="modelValue"
          :readonly="readOnly || transposing"
          :placeholder="readOnly ? undefined : t('components.jianpuEditor.placeholder')"
          :aria-describedby="readOnly && !modelValue ? 'jianpu-empty-hint' : undefined"
          :class="['editor-textarea', {
            'syntax-highlight-enabled': syntaxHighlight || syntaxDiagnostics.length || ctrlHoverOffset !== null,
            'source-note-link-active': ctrlHoverAnchor !== null,
          }]"
          spellcheck="false"
          @input="onInput"
          @scroll="syncScroll"
          @click="handleEditorClick"
          @keyup="handleEditorKeyUp"
          @mouseup="emitCursorChange()"
          @select="handleEditorSelection"
          @mousemove="handleEditorMouseMove"
          @mouseleave="clearCtrlHover"
        />
        <div
          v-if="transposing"
          class="editor-transpose-lock"
          role="status"
        >
          <span class="editor-transpose-lock-dot" />
          {{ t('components.jianpuEditor.transposing') }}
        </div>
        <div
          v-for="(style, i) in playbackHighlightStyles"
          :key="i"
          class="editor-playback-highlight"
          :style="style"
        />
        <div
          v-if="errorHighlightStyle"
          class="editor-error-line"
          :style="errorHighlightStyle"
        />
        <div
          v-if="errorHighlightStyle && errorBlinkActive"
          :key="`error-blink-${errorBlinkKey}`"
          class="editor-error-line-blink"
          :style="errorHighlightStyle"
        />
        <div
          v-if="pageFlashStyle && pageFlashActive"
          :key="`page-flash-${pageFlashKey}`"
          class="editor-page-flash"
          :style="pageFlashStyle"
        />
      </div>
      <div
        v-if="readOnly && !modelValue"
        id="jianpu-empty-hint"
        class="editor-empty-hint"
      >
        {{ t('components.jianpuEditor.noBatchPlaceholder') }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { NInputNumber } from 'naive-ui'
import { ref, computed } from 'vue'
import type { PlaybackHighlight } from '../utils/midiSourceMap'
import type { SyntaxDiagnostic, TextAnchor } from '../models/types'
import { t } from '../i18n'
import { hasLiveJianpuPageMarkers } from '../utils/jianpuPageSections'
import { jianpuMeasureIndex } from '../utils/jianpuMeasureIndex'
import EditorPageNavigator from './EditorPageNavigator.vue'
import type { RekeySpanMapping } from '../utils/textAnchorTracking'
import { useAutoTranspose } from '../composables/useAutoTranspose'
import { useEditorViewport } from '../composables/editor/useEditorViewport'
import { useEditorNavigation } from '../composables/editor/useEditorNavigation'
import { useEditorInput } from '../composables/editor/useEditorInput'
import { useEditorLinks } from '../composables/editor/useEditorLinks'
import { useEditorHighlight } from '../composables/editor/useEditorHighlight'
import { useEditorPlayback } from '../composables/editor/useEditorPlayback'

const props = withDefaults(defineProps<{
  modelValue: string
  readOnly?: boolean
  currentNoteIndex?: number
  playbackHighlight?: PlaybackHighlight | null
  syntaxHighlight?: boolean
  syntaxDiagnostics?: SyntaxDiagnostic[]
  activeDiagnosticId?: string | null
  errorLine?: number
  flashLine?: number
  initialMeasureNumber?: number
  scrollPersistenceKey?: string | null
  sourceAnchors?: TextAnchor[]
}>(), {
  currentNoteIndex: -1,
  playbackHighlight: null,
  syntaxHighlight: false,
  syntaxDiagnostics: () => [],
  activeDiagnosticId: null,
  errorLine: -1,
  flashLine: -1,
  initialMeasureNumber: 1,
  scrollPersistenceKey: null,
  sourceAnchors: () => [],
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:initialMeasureNumber': [value: number]
  'cursor-change': [offset: number]
  'locate-source': [sourceId: string | null]
  'rekey-applied': [payload: {
    before: string
    after: string
    anchorMapping: RekeySpanMapping[] | null
  }]
}>()

const initialMeasureNumberModel = computed({
  get: () => props.initialMeasureNumber,
  set: (value: number | null) => emit(
    'update:initialMeasureNumber',
    Math.max(1, Math.trunc(value || 1)),
  ),
})

const numbering = computed(() =>
  jianpuMeasureIndex(props.modelValue, props.initialMeasureNumber),
)
const showPageSummary = computed(() =>
  hasLiveJianpuPageMarkers(props.modelValue) && numbering.value.pages.length > 0,
)
const viewport = useEditorViewport(props)
const { gutterRef, textareaRef, syncScroll } = viewport
const transposing = ref(false)
const { scheduleKeyChangeCheck, flushPendingAutoTranspose } = useAutoTranspose({
  props, transposing, textareaRef, emit,
})
const { emitCursorChange, handleEditorSelection, onInput } = useEditorInput(
  props, emit, textareaRef, transposing, scheduleKeyChangeCheck,
)
const {
  ctrlHoverAnchor, ctrlHoverOffset, handleEditorClick, handleEditorMouseMove,
  clearCtrlHover, handleEditorKeyUp,
} = useEditorLinks(props, emit, viewport, emitCursorChange)
const { highlightedLines, highlightScrollStyle } = useEditorHighlight(props, ctrlHoverAnchor, viewport)
const { playbackHighlightStyles } = useEditorPlayback(props, viewport)
const {
  selectRange, getSelectionRange, focus, scrollToPage, currentPageIndex,
  errorBlinkActive, errorBlinkKey, errorHighlightStyle, pageFlashActive, pageFlashKey, pageFlashStyle,
} = useEditorNavigation(props, emit, viewport, () => numbering.value.pages)

defineExpose({ selectRange, getSelectionRange, flushPendingAutoTranspose, focus, transposing })

</script>

<style scoped src="../styles/JianpuEditor.css"></style>
