import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import test from 'node:test'
import ts from 'typescript'
import { compileScript, parse } from 'vue/compiler-sfc'
import { makeLayoutConfig } from './lib/jianpu-layout-fixture.mjs'

const require = createRequire(import.meta.url)
const { effectScope, nextTick } = require('vue')
const { createPinia, setActivePinia } = require('pinia')
const root = new URL('../src/renderer/src/', import.meta.url)

// Exercise the actual Pinia store and setup functions without a browser or a live backend.
function load(path, imports = {}) {
  const text = readFileSync(new URL(path, root), 'utf8')
  const source = path.endsWith('.vue')
    ? compileScript(parse(text, { filename: path }).descriptor, { id: path }).content
    : text
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const exports = {}
  new Function('exports', 'require', 'window', js)(exports, id => imports[id] ?? require(id), { api: {} })
  return exports
}

const zh = load('i18n/locales/zh-CN/settings.ts')
const en = load('i18n/locales/en-US/settings.ts')
const catalog = load('components/settings/settingsCatalog.ts', {
  '../../i18n/locales/zh-CN/settings': zh,
  '../../i18n/locales/en-US/settings': en,
})
const layout = load('utils/jianpuLayout.ts')
const draftLayout = load('components/settings/draftLayout.ts', { '../../utils/jianpuLayout': layout })
const { visibleSettings, categories, settingsGroups } = catalog
const ids = groups => groups.flatMap(group => group.fields.map(field => field.id))

function fixture(t) {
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
    '../../stores/settings': stores,
    '../../stores/log': { useLogStore: () => ({}) },
    '../../i18n': {}, '../../i18n/notice': {},
    'naive-ui': { useMessage: () => ({}) },
    './useSettingsText': { useSettingsText: () => key => key },
    './settingsCatalog': catalog, './draftLayout': draftLayout,
  }
  const { useSettingsBrowser } = load('components/settings/useSettingsBrowser.ts', imports)
  const browser = scope.run(useSettingsBrowser)
  return { browser, settings, settingsApi, imports, scope }
}

test('the five settings categories expose all rows and labels in both languages', () => {
  assert.deepEqual(Object.keys(categories).map(category => ids(visibleSettings(category, '')).length),
    [9, 14, 9, 23, 4])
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
  settings.ocrProviderOptions = [{ id: 'siliconflow_deepseek_ocr', label: '硅基流动' }]
  for (const [term, expected] of [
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
  const draft = {}
  draftLayout.applyDraftLayout(draft, original)
  assert.deepEqual(draftLayout.draftLayout(draft), original)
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
