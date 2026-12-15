<template>
  <div
    id="workspace-original-pane"
    class="ws-panel ws-left"
  >
    <div class="ws-panel-head">
      <span class="panel-head-title">{{ t('convert.panel.originalStaff') }}</span>
      <span
        v-if="store.originalFileName"
        class="panel-filename"
        :title="store.originalFileName"
      >{{ store.originalFileName }}</span>
      <div
        v-if="canOpenMarkerEditor && !recognizingCurrentPage"
        class="marker-edit-controls"
      >
        <n-button
          size="tiny"
          quaternary
          :class="{ 'marker-edit-trigger': !editMode }"
          :type="editMode ? 'default' : 'primary'"
          @click="editMode ? cancelEditMode() : enterEditMode()"
        >
          <template v-if="!editMode" #icon>
            <n-icon><PencilOutline /></n-icon>
          </template>
          {{ editMode ? t('common.action.cancel') : t('convert.marker.deleteMark') }}
        </n-button>
        <template v-if="editMode">
          <span class="edited-count">{{ t('convert.marker.editedCount', { count: editedCount }) }}</span>
          <n-button
            size="tiny"
            type="primary"
            :loading="applying"
            :disabled="loadingEntities || !canEditMarkers"
            :title="store.originalMusicxml ? undefined : t('convert.marker.missingMusicxml')"
            @click="applyCorrections()"
          >
            <template #icon>
              <n-icon><CheckmarkOutline /></n-icon>
            </template>
            {{ t('convert.marker.apply') }}
          </n-button>
        </template>
      </div>
    </div>
    <div class="ws-panel-body">
      <original-preview
        ref="originalPreviewRef"
        :file-id="store.originalFileId"
        :file-name="store.originalFileName"
        :source-document-file-id="store.currentPage?.sourceDocumentFileId ?? ''"
        :source-document-name="store.currentPage?.sourceDocumentName ?? ''"
        :source-page-index="store.currentPage?.sourcePageIndex ?? -1"
        :source-rotation="store.currentPage?.sourceRotation ?? 0"
        :overlay-file-id="recognizingCurrentPage ? '' : store.overlayFileId"
        :live-overlay="currentLiveOverlay"
        :source-map-file-id="recognizingCurrentPage ? '' : store.sourceMapFileId"
        :clickable-source-ids="clickableSourceIds"
        :mapped-source-ids="mappedSourceIds"
        :busy="applying"
        :selected-source-id="selectedSourceId"
        :editable="editMode && !recognizingCurrentPage"
        :entities="correctableEntities"
        :applied-candidate-selections="effectiveCandidateSelections"
        :suspicious-glyphs="correctableSheet?.suspicious_glyphs"
        :selected-glyph-id="selectedGlyphId"
        :deleted-entity-ids="deletedEntityIds"
        :applied-deleted-source-ids="appliedDeletedSourceIds"
        :entity-width="correctableSheet?.width"
        :entity-height="correctableSheet?.height"
        @select-source="$emit('select-source', $event)"
        @toggle-delete="toggleEntityDelete"
        @select-glyph="selectSuspiciousGlyph"
      >
        <template #marker-editor="{ close }">
          <MarkerInspector
            v-if="editMode && selectedEntity"
            mode="entity"
            :attention="selectedEntity.attention"
            :low-confidence="selectedEntity.low_confidence"
            :tag="selectedEntity.tag"
            :shape="selectedEntity.shape"
            :original-shape="selectedEntity.shape"
            :selected-shape="selectedCandidateShape"
            :current-score="selectedEntityDisplayGrade"
            :candidates="selectedEntityCandidates"
            :disabled="applying"
            @select="selectCandidate(selectedEntity.source_id, $event)"
            @close="close"
          />
          <MarkerInspector
            v-else-if="editMode && selectedGlyph"
            mode="glyph"
            :tag="selectedGlyph.tag"
            :shape="selectedGlyph.shape || 'UNKNOWN'"
            :original-shape="selectedGlyph.shape || ''"
            :selected-shape="selectedCandidateShape"
            :current-score="selectedEntityDisplayGrade"
            :candidates="selectedGlyphCandidates"
            :disabled="applying"
            @select="selectCandidate(selectedGlyph.glyph_id, $event)"
            @close="close"
          />
        </template>
      </original-preview>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { NButton, NIcon } from 'naive-ui'
import { CheckmarkOutline, PencilOutline } from '@vicons/ionicons5'
import { useWorkspaceStore } from '../stores/workspace'
import type { useMarkerCorrection } from '../composables/useMarkerCorrection'
import { t } from '../i18n'
import OriginalPreview from './OriginalPreview.vue'
import MarkerInspector from './MarkerInspector.vue'

const props = defineProps<{
  correction: ReturnType<typeof useMarkerCorrection>
  recognizingCurrentPage: boolean
  currentLiveOverlay?: { taskId: string; eventId: number }
  clickableSourceIds: string[]
  mappedSourceIds: string[]
  selectedSourceId: string
}>()
defineEmits<{ 'select-source': [sourceId: string] }>()
const store = useWorkspaceStore()
const originalPreviewRef = ref<InstanceType<typeof OriginalPreview> | null>(null)
const {
  editMode, deletedEntityIds, effectiveCandidateSelections,
  selectedGlyphId, selectedGlyph, selectedEntityCandidates, selectedGlyphCandidates,
  appliedDeletedSourceIds, correctableSheet, correctableEntities, selectedEntity,
  selectedCandidateShape, selectedEntityDisplayGrade, applying, loadingEntities,
  canEditMarkers, canOpenMarkerEditor, enterEditMode, cancelEditMode,
  selectCandidate, selectSuspiciousGlyph, toggleEntityDelete,
  editedCount, applyCorrections,
} = props.correction

async function locateSource(sourceId: string): Promise<boolean> {
  return await originalPreviewRef.value?.locateSource(sourceId) ?? false
}

defineExpose({ locateSource })
</script>

<style scoped src="../styles/WorkspacePanel.css"></style>
<style scoped>
.panel-head-title {
  flex: 0 0 auto;
  white-space: nowrap;
}

.panel-filename {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  font-weight: 400;
  color: var(--text-tertiary);
  font-size: 10px;
  letter-spacing: 0;
  text-align: right;
  text-overflow: ellipsis;
  text-transform: none;
  white-space: nowrap;
}

.ws-panel-body > .original-preview {
  flex: 1 1 auto;
  min-width: 0;
}

/* 编辑入口与提交按钮放在面板标题行内，保持单行高度 */
.marker-edit-controls {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.theme-dark .marker-edit-trigger {
  color: var(--accent);
}

.edited-count {
  padding: 0 7px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-primary) 7%, transparent);
  color: var(--text-secondary);
  font-size: 10px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0;
  line-height: 16px;
  text-transform: none;
  white-space: nowrap;
}
</style>
