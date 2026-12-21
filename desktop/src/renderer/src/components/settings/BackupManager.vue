<template>
  <details
    class="backup"
    @toggle="onToggle"
  >
    <summary>{{ zh ? '数据备份与恢复' : 'Backup and restore' }}</summary>
    <SettingsFormRow :label="zh ? '保留升级备份' : 'Upgrade backups to keep'">
      <NSelect
        :value="list?.keep ?? 5"
        :options="counts"
        :disabled="busy"
        style="max-width: 100px"
        @update:value="value => run('keep', String(value))"
      />
      <NButton
        :loading="busy"
        @click="run('manual')"
      >
        {{ zh ? '立即备份' : 'Back up now' }}
      </NButton>
      <NButton
        v-if="list?.entries.length"
        @click="open"
      >
        {{ zh ? '打开备份目录' : 'Open backup folder' }}
      </NButton>
    </SettingsFormRow>
    <p
      v-if="list"
      class="folder"
    >
      {{ list.directory }}
    </p>
    <p>{{ zh ? '升级前自动备份。手动备份与恢复前的副本会一直保留。备份含密钥，请勿分享。' : 'Automatic before upgrades. Manual and pre-restore copies are kept. Backups include secrets. Keep them private.' }}</p>
    <p v-if="list?.pending">
      {{ zh ? '重启软件后恢复所选备份' : 'Restart to restore the selected backup' }}
      <NButton
        size="small"
        @click="run('cancel')"
      >
        {{ zh ? '取消恢复' : 'Cancel restore' }}
      </NButton>
    </p>
    <p
      v-if="error"
      role="alert"
    >
      {{ error }}
    </p>
    <div
      v-for="item in list?.entries"
      :key="item.id"
      class="snapshot"
    >
      <span>{{ new Date(item.created).toLocaleString() }} · {{ item.version === 'legacy' ? (zh ? '旧版' : 'Previous version') : item.version }} · {{ kind(item.kind) }}</span>
      <span>{{ item.count }} {{ zh ? '条历史' : item.count === 1 ? 'batch' : 'batches' }} · {{ (item.bytes / 1048576).toFixed(2) }} MB</span>
      <NButton
        size="small"
        :disabled="busy || !!list?.pending"
        @click="restore(item)"
      >
        {{ zh ? '恢复' : 'Restore' }}
      </NButton>
    </div>
  </details>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { NButton, NSelect, useDialog } from 'naive-ui'
import type { BackupAction, BackupList } from '../../../../shared/ipc'
import { locale } from '../../i18n'
import SettingsFormRow from './SettingsFormRow.vue'

const zh = computed(() => locale.value === 'zh-CN')
const counts = [3, 5, 10, 20].map(value => ({ label: String(value), value }))
const dialog = useDialog()
const list = ref<BackupList>()
const error = ref('')
const busy = ref(false)

function kind(key: string) {
  const labels: Record<string, string> = { upgrade: '升级前', manual: '手动', 'before-restore': '恢复前', 'before-switch': '切换前' }
  return zh.value ? labels[key] ?? key : key
}

async function run(action: BackupAction, value?: string) {
  busy.value = true
  error.value = ''
  try { list.value = await window.api.backups(action, value) }
  catch (err) { error.value = String(err) }
  finally { busy.value = false }
}

function onToggle(event: Event) {
  if (event.target instanceof Element && event.target.hasAttribute('open')) void run('list')
}

async function open() {
  if (!list.value) return
  try { await window.api.openFolder(list.value.directory) }
  catch (err) { error.value = String(err) }
}

function restore(item: BackupList['entries'][number]) {
  dialog.warning({
    title: new Date(item.created).toLocaleString() + ' · ' + item.count,
    content: zh.value
      ? '下次启动将先备份当前数据，再恢复历史、原谱、设置、对话和任务。请确认已保存所有编辑。'
      : 'Next launch will back up current data and restore history, originals, settings, chat and tasks. Save all edits first.',
    positiveText: zh.value ? '确认恢复' : 'Restore',
    negativeText: zh.value ? '取消' : 'Cancel',
    onPositiveClick: () => run('restore', item.id),
  })
}
</script>

<style scoped>
.backup { padding: 12px 24px; border-bottom: 1px solid var(--n-border-color); }
summary { cursor: pointer; font-weight: 600; }
.snapshot { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; padding: 6px 0; }
p { font-size: 13px; overflow-wrap: anywhere; }
</style>
