import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'

const require = createRequire(import.meta.url)
const { effectScope, nextTick, ref } = require('vue')
const { createPinia, setActivePinia } = require('pinia')
const load = (file, mocks = {}) => createLoader(mocks)(file)

const zh = load('i18n/locales/zh-CN/settings.ts')
const en = load('i18n/locales/en-US/settings.ts')
const catalog = load('components/settings/settingsCatalog.ts', {
  '../../i18n/locales/zh-CN/settings': zh,
  '../../i18n/locales/en-US/settings': en,
})
const layout = load('utils/jianpuLayout.ts')
const { visibleSettings, categories, settingsGroups } = catalog
const ids = groups => groups.flatMap(group => group.fields.map(field => field.id))

function fixture(t) {
  const previous = globalThis.window
  globalThis.window = { api: { getStoragePaths: async () => ({ dataDir: "", cacheDir: "", configPath: "" }) } }
  t.after(() => { if (previous === undefined) delete globalThis.window; else globalThis.window = previous })
  setActivePinia(createPinia())
  const scope = effectScope()
  t.after(() => scope.stop())
  const settingsApi = {}
  const stores = load('stores/settings.ts', {
    '../api/client': { requireData: async promise => (await promise).data },
    '../api/settings': { settingsApi },
    '../i18n': { locale: { value: 'zh-CN' } },
    '../utils/jianpuLayout': layout,
  })
  const settings = stores.useSettingsStore()
  settings.beginEdit()
  const imports = {
    '../../stores/engineState': { selectedEngine: ref('audiveris'), engineState: ref({}) },
    '../../stores/settings': stores,
    '../../stores/log': { useLogStore: () => ({}) },
    '../../i18n': {}, '../../i18n/notice': {},
    'naive-ui': { useMessage: () => ({}) },
    './useSettingsText': { useSettingsText: () => key => key },
    './settingsCatalog': catalog,
  }
  const { useSettingsBrowser } = load('components/settings/useSettingsBrowser.ts', imports)
  const browser = scope.run(useSettingsBrowser)
  return { browser, settings, settingsApi, imports, scope }
}

test('the five settings categories expose all rows and labels in both languages', () => {
  assert.deepEqual(Object.keys(categories).map(category => ids(visibleSettings(category, '')).length),
    [9, 14, 15, 24, 5])
  assert.equal(new Set(settingsGroups.map(group => group.title)).size, settingsGroups.length)
  for (const group of settingsGroups) {
    for (const key of [group.title, ...group.fields.map(f => f.label)]) {
      const [section, name] = key.split('.')
      assert.ok(zh.default[section][name]?.trim(), key)
      assert.ok(en.default[section][name]?.trim(), key)
      assert.doesNotMatch(en.default[section][name], /[一-鿿]/u)
    }
  }
})

test('search crosses languages and matches public names and paths without indexing keys', t => {
  const { settings, browser } = fixture(t)
  settings.draft.providers.ocr.apiKey = 'private-credential'
  settings.draft.dataDir = 'private-directory'
  settings.draftProviderDetails.ocr.model = 'recognizer-123'
  settings.providerOptions.ocr = [{ id: 'siliconflow_deepseek_ocr', label: '硅基流动' }]
  for (const [term, expected] of [
    ['启动页面', ['startupPage']], ['startup page', ['startupPage']],
    ['   JDK   25 ', ['javaHome']], ['二值化', ['audiverisBinarizationThreshold']],
    ['note font', ['jianpu_note_font']], ['recognizer-123 token', ['apiKey']],
    ['SiliconFlow 密钥', ['apiKey']], ['private-directory', ['dataDir']], ['private-credential', []],
  ]) {
    browser.query.value = term
    assert.deepEqual([...browser.matches.value.values()].flatMap(set => [...set]), expected)
  }
})

test('layout edits round-trip the batch fields and undo preserves unrelated draft values', async t => {
  const { settings, browser } = fixture(t)
  const original = makeLayoutConfig({ jianpu_voice_gap_px: 12.75 })
  const initial = browser.layout.value
  browser.layout.value = original
  assert.deepEqual(settings.draft.layout, original)
  assert.notEqual(browser.layout.value, original)
  browser.layout.value = initial
  const group = settingsGroups.find(g => g.title === 'appearance.layoutVoices')
  const before = browser.layout.value
  browser.layout.value = { ...before, jianpu_system_gap_px: 21, jianpu_note_weight: 505 }
  assert.equal(browser.changes.value.total, 2)
  assert.equal(settings.draftDirty, true)
  await browser.reset(group, 'jianpu_system_gap_px')
  assert.equal(browser.changes.value.total, 1)
  assert.equal(browser.layout.value.jianpu_note_weight, 505)
  await browser.reset(settingsGroups.find(g => g.title === 'appearance.layoutTypography'), 'jianpu_note_weight')
  assert.equal(settings.draftDirty, false)
  assert.deepEqual(browser.layout.value, before)
})

test('manual binarization and DPI values survive switching to automatic and back', async t => {
  const { settings, imports, scope, browser } = fixture(t)
  const component = load('components/settings/ToolSettingControl.vue', {
    ...imports, './PathSettingControl.vue': {}, './SettingsNumber.vue': {}, './SettingsChoice.vue': {},
  }).default
  for (const [field, min, max, manual] of [
    ['audiverisBinarizationThreshold', 1, 254, 193], ['pdfUploadDpi', 72, 600, 322],
  ]) {
    const control = scope.run(() => component.setup({ field }, { expose() {}, emit() {} }))
    assert.equal(control.numeric.value.min, min)
    assert.equal(control.numeric.value.max, max)
    assert.equal(control.automatic.value, true)
    control.automatic.value = false
    control.numberValue.value = manual
    await nextTick()
    control.automatic.value = true
    assert.equal(settings.draft[field], 0)
    control.automatic.value = false
    assert.equal(settings.draft[field], manual)
    browser.setInvalid(field, 'out of range')
    assert.equal(browser.canSave.value, false)
    browser.setInvalid(field, '')
    assert.equal(browser.canSave.value, true)
  }
})

test('discard ignores late provider responses and key removal differs from an unchanged key', async t => {
  const { settings, settingsApi } = fixture(t)
  let resolve
  settingsApi.get = () => new Promise(done => { resolve = done })
  settings.draft.providers.ocr.provider = 'alternate'
  const pending = settings.loadDraftProviderDetails('ocr')
  settings.discardDraft()
  resolve({ data: { ocr_api_key: 'late-response' } })
  await pending
  assert.equal(settings.draftDirty, false)
  assert.equal(settings.providerDetailLoading.ocr, false)
  const updates = []
  settingsApi.update = async request => {
    updates.push(JSON.parse(JSON.stringify(request)))
    return { data: { ...makeLayoutConfig(), ocr_api_key: request.ocr_api_key ?? 'test-key' } }
  }
  settings.setDraftApiKey('ocr', 'test-key')
  await settings.applyDraft()
  settings.draft.layout.jianpu_note_weight = 505
  await settings.applyDraft()
  settings.setDraftApiKey('ocr', '')
  await settings.applyDraft()
  assert.equal(updates[0].ocr_api_key, 'test-key')
  assert.equal(Object.hasOwn(updates[1], 'ocr_api_key'), false)
  for (const kind of catalog.providerKinds) assert.equal(Object.hasOwn(updates[1], kind + '_provider'), false)
  assert.equal(updates[2].ocr_api_key, '')
})

test('saving unrelated settings preserves the active Audiveris path', async t => {
  const { settings, settingsApi } = fixture(t)
  const data = { ...makeLayoutConfig(), audiveris_path: 'old/lib/audiveris.jar' }
  settingsApi.get = async () => ({ data })
  await settings.load()
  assert.equal(settings.loaded, true)
  settings.beginEdit()

  const updates = []
  data.audiveris_path = 'current/lib/audiveris.jar'
  settingsApi.update = async request => {
    updates.push(JSON.parse(JSON.stringify(request)))
    data.audiveris_path = request.audiveris_path ?? data.audiveris_path
    return { data }
  }
  settings.draft.layout.jianpu_note_weight = 505
  await settings.applyDraft()
  assert.equal(Object.hasOwn(updates[0], 'audiveris_path'), false)
  assert.equal(settings.draft.audiverisPath, 'current/lib/audiveris.jar')

  settings.draft.audiverisPath = 'another/lib/audiveris.jar'
  await settings.applyDraft()
  assert.equal(updates[1].audiveris_path, 'another/lib/audiveris.jar')
  settings.draft.audiverisPath = ''
  await settings.applyDraft()
  assert.equal(updates[2].audiveris_path, '')
})

test('shared provider edits, undo and removal use the same key across both services', async t => {
  const { settings, settingsApi, browser } = fixture(t)
  const profile = 'agnes_3_0_flash'
  const data = {
    ...makeLayoutConfig(), ai_provider: profile, assistant_provider: profile,
    ai_api_key: 'fixture-key', assistant_api_key: 'fixture-key',
  }
  settingsApi.get = async () => ({ data })
  await settings.load()
  assert.equal(settings.loaded, true)
  settings.beginEdit()
  const group = settingsGroups.find(g => g.provider === 'assistant')
  settings.setDraftApiKey('ai', 'edited')
  assert.equal(settings.draft.providers.assistant.apiKey, 'edited')
  await browser.reset(group, 'apiKey')
  assert.equal(settings.draftDirty, false)

  settings.draft.providers.assistant.provider = 'deepseek_official_assistant'
  settingsApi.get = async () => ({ data: { ...data, assistant_api_key: '' } })
  await settings.loadDraftProviderDetails('assistant')
  settings.setDraftApiKey('ai', 'changed-while-separate')
  assert.equal(settings.draft.providers.assistant.apiKey, '')
  settingsApi.get = async () => ({ data })
  await browser.reset(group, 'provider')
  assert.equal(settings.draft.providers.assistant.apiKey, 'changed-while-separate')
  settings.setDraftApiKey('assistant', '')
  settingsApi.update = async request => {
    assert.equal(request.ai_api_key, '')
    assert.equal(request.assistant_api_key, '')
    assert.equal(request.ocr_api_key, undefined)
    return { data: { ...data, ai_api_key: '', assistant_api_key: '' } }
  }
  await settings.applyDraft()
  assert.equal(settings.draftDirty, false)
})

test('layout preview aborts stale reads and releases the last complete page on disposal', async t => {
  const { settings, scope, imports } = fixture(t)
  const pending = []
  const released = []
  const calls = []
  const timers = new Map()
  t.mock.method(globalThis, 'setTimeout', fn => { timers.set(fn, fn); return fn })
  t.mock.method(globalThis, 'clearTimeout', fn => { timers.delete(fn) })
  t.mock.method(URL, 'createObjectURL', blob => 'blob:' + blob)
  t.mock.method(URL, 'revokeObjectURL', url => released.push(url))
  const { useLayoutPreview } = load('components/settings/useLayoutPreview.ts', {
    ...imports,
    '../../api/client': {
      fetchFileBlob: async id => { calls.push(id); return { data: id } },
      requireData: async result => (await result).data,
    },
    '../../api/render': { renderApi: {
      batchA4: (req, signal) => new Promise(resolve => pending.push({
        signal, resolve: id => resolve({ data: { pages: [{ svg_file_id: id }] } }),
      })),
    } },
  })
  const view = scope.run(() => useLayoutPreview({ layout: makeLayoutConfig() }))
  function start() {
    const fn = timers.keys().next().value
    timers.delete(fn)
    return fn()
  }
  const first = start()
  settings.draft.locale = settings.draft.locale === 'zh-CN' ? 'en-US' : 'zh-CN'
  await nextTick()
  assert.equal(pending[0].signal.aborted, true)
  const fresh = start()
  pending[1].resolve('new')
  await fresh
  pending[0].resolve('old')
  await first
  assert.deepEqual(calls, ['new'])
  assert.deepEqual([...view.pages.value], ['blob:new'])
  scope.stop()
  assert.deepEqual(released, ['blob:new'])
})

test('Copista shows a bounded threshold only when candidates are enabled', async t => {
  const { browser, imports, settings } = fixture(t)
  browser.category.value = 'tools-storage'
  const engine = imports['../../stores/engineState'].selectedEngine
  for (const device of ['copista-cpu', 'copista-cuda']) {
    settings.draft.copistaCandidates = false
    engine.value = device
    assert.deepEqual([...browser.matches.value.get('tools.copista')],
      ['copistaAttention', 'copistaConfidence', 'copistaCandidates'])
    assert.equal(browser.matches.value.has('tools.performance'), false)
    settings.draft.copistaCandidates = true
    assert.equal(browser.matches.value.get('tools.copista').size, 3)
    settings.draft.copistaCandidateFloor = 3
    settings.draft.copistaConfidence = 1
    await nextTick()
    assert.equal(settings.draft.copistaCandidateFloor, 0.9)
    browser.setInvalid('copistaCandidates', 'range')
    settings.draft.copistaCandidates = false
    await nextTick()
    assert.equal(browser.issues.value.has('copistaCandidates'), false)
  }
  engine.value = 'audiveris'
  assert.equal(browser.matches.value.has('tools.copista'), false)
})

test('engine tabs preserve drafts and default, search spans all parameter groups', t => {
  const { browser, imports, settings } = fixture(t)
  browser.category.value = 'tools-storage'
  const engine = imports['../../stores/engineState'].selectedEngine
  engine.value = 'audiveris'
  browser.engineTab.value = 'copista'
  settings.draft.copistaConfidence = 3
  assert.ok(browser.matches.value.has('tools.copista'))
  browser.engineTab.value = 'general'
  assert.deepEqual([...browser.matches.value.get('tools.common')], ['pdfUploadDpi', 'omrMaxParallelPages'])
  assert.equal(browser.matches.value.has('storage.location'), false)
  assert.equal(browser.matches.value.has('tools.copista'), false)
  browser.query.value = 'copistaConfidence'
  assert.ok(browser.matches.value.has('tools.copista'))
  browser.query.value = ''
  assert.equal(browser.engineTab.value, 'general')
  browser.engineTab.value = 'copista'
  assert.equal(settings.draft.copistaConfidence, 3)
  assert.equal(engine.value, 'audiveris')
})

test('candidate switch and threshold share search, change count and undo', async t => {
  const { browser, settings } = fixture(t)
  const group = settingsGroups.find(g => g.title === 'tools.copista')
  browser.query.value = '候选提取阈值'
  assert.deepEqual([...browser.matches.value.get(group.title)], ['copistaCandidates'])
  const saved = settings.draftBaseline
  const count = browser.changes.value.total
  settings.draft.copistaCandidateFloor = 0.4
  assert.equal(browser.changes.value.total, count + 1)
  settings.draft.copistaCandidates = !saved.copistaCandidates
  await nextTick()
  assert.equal(settings.draft.copistaCandidateFloor, 0.4)
  assert.equal(browser.changes.value.total, count + 1)
  await browser.reset(group, 'copistaCandidates')
  assert.equal(settings.draft.copistaCandidates, saved.copistaCandidates)
  assert.equal(settings.draft.copistaCandidateFloor, saved.copistaCandidateFloor)
  assert.equal(browser.changes.value.total, count)
})

test('storage follows file export and remains searchable from engine settings', t => {
  const { browser } = fixture(t)
  browser.category.value = 'conversion'
  assert.deepEqual([...browser.matches.value.keys()].slice(-2), ['conversion.export', 'storage.location'])
  assert.deepEqual([...browser.matches.value.get('storage.location')], ['dataDir', 'cacheDir', 'cacheUsage'])
  browser.category.value = 'tools-storage'
  assert.equal(browser.matches.value.has('storage.location'), false)
  browser.query.value = '缓存管理'
  assert.deepEqual([...browser.matches.value.get('storage.location')], ['cacheUsage'])
})

test('API key buttons follow unsaved provider and language changes in every service', t => {
  const { settings, imports, scope } = fixture(t)
  const language = ref('zh-CN')
  const component = load('components/settings/ServiceSettingControl.vue', {
    ...imports,
    '@vicons/ionicons5': {},
    './useSettingsText': { useSettingsTranslation: () => ({ language, t: key => key }) },
  }).default
  for (const [kind, suffix] of [['ocr', 'ocr'], ['ai', 'vision'], ['assistant', 'assistant']]) {
    const control = scope.run(() => component.setup({ field: 'provider', kind }, { expose() {} }))
    const draft = settings.draft.providers[kind]
    language.value = 'zh-CN'
    draft.provider = 'deepseek_official_' + suffix
    assert.equal(control.links.value.keys, 'https://platform.deepseek.com/api_keys')
    assert.equal(control.links.value.guide, 'https://www.score-trans.com/manual/ai#ai-config')
    draft.provider = kind === 'ocr' ? 'siliconflow_deepseek_ocr' : 'agnes_3_0_flash'
    language.value = 'en-US'
    const section = kind === 'ocr' ? 'siliconflow' : 'agnes'
    assert.equal(control.links.value.guide, 'https://www.score-trans.com/en/manual/ai#ai-key-' + section)
    assert.equal(control.links.value.keys, kind === 'ocr'
      ? 'https://cloud.siliconflow.cn/me/account/ak' : 'https://platform.agnes-ai.com/')
    draft.provider = 'sensenova_6_8_flash'
    assert.equal(control.links.value.keys, 'https://www.sensenova.cn/token-plan')
    draft.provider = 'custom'
    assert.equal(control.links.value.keys, undefined)
    assert.equal(control.links.value.guide, 'https://www.score-trans.com/en/manual/ai#ai-config')
  }
})

test('provider switching retains edits and removals until discarded', async t => {
  const { settings, settingsApi } = fixture(t)
  const original = 'siliconflow_deepseek_ocr'
  const alternate = 'deepseek_official_ocr'
  settingsApi.get = async query => ({ data: {
    ...makeLayoutConfig(), ocr_provider: query?.ocr_provider ?? original,
    ocr_api_key: query?.ocr_provider === alternate ? 'second' : 'first',
  } })
  await settings.load()
  assert.equal(settings.loaded, true)
  settings.beginEdit()
  const select = async id => {
    settings.draft.providers.ocr.provider = id
    await settings.loadDraftProviderDetails('ocr')
    return settings.draft.providers.ocr.apiKey
  }
  settings.setDraftApiKey('ocr', 'new')
  assert.equal(await select(alternate), 'second')
  settings.setDraftApiKey('ocr', '')
  assert.equal(await select(original), 'new')
  assert.equal(settings.draftDirty, true)
  assert.equal(await select(alternate), '')
  settings.discardDraft()
  assert.equal(await select(alternate), 'second')
  assert.equal(await select(original), 'first')
})
