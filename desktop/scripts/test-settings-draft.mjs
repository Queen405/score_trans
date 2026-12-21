import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'

const require = createRequire(import.meta.url)
const { createPinia, setActivePinia } = require('pinia')

test('排版与密钥草稿独立，取消不写设置，保存只提交用户修改过的密钥', async t => {
  const original = globalThis.window
  t.after(() => { globalThis.window = original })
  const locations = { dataDir: 'data', cacheDir: 'cache', configPath: 'paths.json' }
  globalThis.window = { api: { getStoragePaths: async () => locations } }
  const layout = makeLayoutConfig({ jianpu_note_font: 'arial', jianpu_system_gap_px: 0 })
  let data = {
    ...layout, ai_provider: 'vision', ai_api_key: 'key', ai_api_key_set: true,
    ocr_api_key: 'other', assistant_api_key: 'chat',
    data_dir: locations.dataDir, cache_dir: locations.cacheDir,
  }
  const updates = []
  const load = createLoader({
    '../i18n': { locale: { value: 'zh-CN' } },
    '../api/client': { requireData: result => result },
    '../api/settings': { settingsApi: {
      get: () => data,
      update(payload) {
        const request = JSON.parse(JSON.stringify(payload))
        updates.push(request)
        data = { ...data, ...request }
        return data
      },
    } },
  })
  setActivePinia(createPinia())
  const store = load('stores/settings.ts').useSettingsStore()
  await store.load()
  store.beginEdit()
  const draft = store.draft
  assert.deepEqual(draft.layout, layout)
  draft.layout.jianpu_system_gap_px = 13
  draft.providers.ai.apiKey = 'wrong'
  assert.equal(store.draftDirty, true)
  assert.equal(store.jianpuLayoutRequest.jianpu_system_gap_px, 0)
  store.discardDraft()
  assert.equal(store.draft, draft)
  assert.equal(draft.providers.ai.apiKey, 'key')
  assert.equal(store.draftDirty, false)
  assert.equal(updates.length, 0)
  draft.layout.jianpu_break_beams_at_beat = false
  draft.layout.jianpu_margin_left_mm = 14
  draft.providers.ai.apiKey = ' changed '
  await store.applyDraft()
  assert.equal(updates.length, 1)
  const [payload] = updates
  for (const field of Object.keys(layout)) assert.equal(payload[field], store.jianpuLayoutRequest[field], field)
  assert.equal(store.jianpuLayoutRequest.jianpu_break_beams_at_beat, false)
  assert.equal(payload.jianpu_margin_left_mm, 14)
  assert.equal(payload.ai_api_key, 'changed')
  assert.equal('assistant_api_key' in payload, false)
  assert.equal('ocr_api_key' in payload, false)
  assert.equal(store.draftDirty, false)
})

test('AI review concurrency keeps the four choices and caps previous higher settings', () => {
  const { readPreferences } = createLoader()('stores/settingsDraft.ts')
  assert.equal(readPreferences({}).aiReviewConcurrency, 1)
  for (const value of [1, 2, 3, 4, 5, 8]) {
    assert.equal(readPreferences({ ai_review_concurrency: value }).aiReviewConcurrency, Math.min(value, 4))
  }
})

test('preferences preserve explicit zero and false, without mixing credentials into layout', () => {
  const { readPreferences } = createLoader()('stores/settingsDraft.ts')
  const source = {
    jianpu_beat_gap_percent: 0, jianpu_margin_bottom_mm: 0, jianpu_balance_systems: false,
    jianpu_system_gap_px: 0, jianpu_part_gap_px: null, ai_api_key: 'do-not-copy',
    jianpu_auto_transpose: false, audiveris_auto_upscale: false,
  }
  const prefs = readPreferences(source)
  assert.deepEqual(prefs.layout, makeLayoutConfig({
    jianpu_note_font: 'arial', jianpu_beat_gap_percent: 0, jianpu_margin_bottom_mm: 0,
    jianpu_balance_systems: false, jianpu_system_gap_px: 0,
  }))
  assert.equal(prefs.jianpuAutoTranspose, false)
  assert.equal(prefs.audiverisAutoUpscale, false)
  assert.doesNotMatch(JSON.stringify(prefs), /do-not-copy/)
  prefs.layout.jianpu_note_font = 'arimo'
  assert.equal(readPreferences({}).layout.jianpu_note_font, 'arial')
})

test('启动页面仅保存后生效，重开时使用所选页面，异常值默认识别', async t => {
  const original = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const values = new Map()
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) },
  })
  t.after(() => {
    if (original) Object.defineProperty(globalThis, 'localStorage', original)
    else delete globalThis.localStorage
  })
  const load = createLoader({
    '../i18n': { locale: { value: 'zh-CN' } },
    '../api/client': { requireData: result => result },
    '../api/settings': { settingsApi: { update: payload => payload } },
    '../../stores/workspace': { useWorkspaceStore: () => ({}) },
    '../../stores/log': { useLogStore: () => ({}) },
    '../../i18n': {}, '../../i18n/notice': {}, '../workspacePersistence': {},
    vue: { ...require('vue'), onMounted() {}, onUnmounted() {} },
  })
  const { useAppNavigation } = load('composables/app/useAppNavigation.ts')
  const { useSettingsStore } = load('stores/settings.ts')
  function start() {
    setActivePinia(createPinia())
    const settings = useSettingsStore()
    settings.beginEdit()
    const { activeTab } = useAppNavigation({ convertViewRef: { value: null } })
    return { settings, activeTab }
  }
  const first = start()
  assert.equal(first.activeTab.value, 'recognize')
  first.settings.draft.startupPage = 'convert'
  assert.equal(first.settings.draftDirty, true)
  first.settings.discardDraft()
  assert.equal(first.settings.draft.startupPage, 'recognize')
  first.settings.draft.startupPage = 'convert'
  await first.settings.applyDraft()
  assert.equal(first.activeTab.value, 'recognize')
  const second = start()
  assert.equal(second.activeTab.value, 'convert')
  second.settings.draft.startupPage = 'recognize'
  await second.settings.applyDraft()
  assert.equal(start().activeTab.value, 'recognize')
  values.set(load('stores/settingsDraft.ts').STARTUP_PAGE_KEY, 'settings')
  assert.equal(start().activeTab.value, 'recognize')
})
