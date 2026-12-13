import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

function moduleUrl(url) {
  const code = ts.transpileModule(readFileSync(url, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
  const inline = code.replace(/from '([.][^']+)'/g, (_, path) =>
    "from '" + moduleUrl(new URL(path + '.ts', url)) + "'")
  return 'data:text/javascript;base64,' + Buffer.from(inline).toString('base64')
}

const guide = await import(moduleUrl(new URL('../src/renderer/src/views/syntax/guide.ts', import.meta.url)))
const { chapterPages, groupsFor, guideEntry, messages, pageFor, panelSizes, relatedEntries, searchGuide } = guide
const ids = page => groupsFor(page).flatMap(group => group.ids)

test('both languages cover every group, example and related link', () => {
  const entries = new Set(['quickStart'])
  for (const page of ['ref', ...chapterPages]) {
    assert.equal(new Set(ids(page)).size, ids(page).length)
    for (const group of groupsFor(page)) {
      assert.ok(group.ids.length)
      for (const language of Object.values(messages)) assert.ok(language.sections[group.id])
      group.ids.forEach(id => entries.add(id))
    }
  }
  for (const locale of ['zh-CN', 'en-US']) {
    assert.deepEqual(new Set(Object.keys(messages[locale].entries)), entries)
    for (const id of entries) {
      const entry = guideEntry(id, locale)
      for (const value of [entry.name, entry.notation, entry.description, entry.summary, entry.example]) {
        assert.ok(value.trim(), id)
        if (locale === 'en-US') assert.doesNotMatch(value, /[一-鿿]/u, id)
      }
      assert.equal(entry.description.split('「').length, entry.description.split('」').length)
      for (const other of relatedEntries(id)) {
        assert.notEqual(other, id)
        assert.ok(ids(pageFor(other, 'start')).includes(other))
      }
    }
  }
})

test('search ranks exact matches across languages, honors synonyms and deduplicates the reference', () => {
  const search = q => searchGuide(q, 'ref').flatMap(group => group.ids)
  for (const [query, id] of [
    ['  SLUR ', 'slur'], ['连音线', 'slur'], ['跳房子', 'endings'],
    ['triplet', 'triplet'], ['三连音', 'triplet'], ['w0 |*8', 'multirest'],
    ['^lg', 'erhuOutwardBow'], ['q{star}', 'englishWords'], ['h{star}', 'lyricsBlock'],
  ]) {
    const results = search(query)
    assert.ok(results.includes(id), query)
    assert.equal(results.length, new Set(results).size)
  }
  assert.equal(search('tie')[0], 'tie')
  assert.equal(search('连音线')[0], 'slur')
  assert.equal(search('triplet')[0], 'triplet')
  assert.deepEqual(search('not-a-notation-term-zz'), [])
  assert.deepEqual(searchGuide('', 'tech'), groupsFor('tech'))
})

test('example source, header and playback availability follow the notation being taught', () => {
  assert.equal(guideEntry('degrees', 'zh-CN').header, undefined)
  assert.equal(guideEntry('keyChange', 'en-US').header, 'key')
  assert.equal(guideEntry('meterChange', 'zh-CN').header, 'meter')
  assert.equal(guideEntry('tempoChange', 'en-US').header, 'tempo')
  assert.equal(guideEntry('quickStart', 'zh-CN').header, 'all')
  assert.match(guideEntry('quickStart', 'en-US').example, /h\{star\}/)
  assert.match(guideEntry('quickStart', 'zh-CN').example, /h晶/)
  for (const id of ['multirest', 'quarterTone', 'threeQuarterTone', 'microtones']) {
    assert.equal(guideEntry(id, 'en-US').silent, true)
  }
  assert.ok(guideEntry('repeatMeasure', 'zh-CN').example.includes('*2 :|'))
  assert.ok(guideEntry('repeatCount', 'en-US').example.includes('*10 :|'))
  assert.equal(guideEntry('slur', 'zh-CN', true).example, guideEntry('slur', 'en-US').example)
  assert.equal(guideEntry('tupletDuration', 'zh-CN').notation, '2/3$q1. s2$')
})

test('pane limits keep the table usable and reserve space for the navigation', () => {
  const defaults = panelSizes(1306, 1358, true, {})
  assert.equal(defaults.nav.width, 200)
  assert.equal(defaults.info.width, 332)
  for (const width of [1051, 1100, 1250, 1358, 1707, 2560]) {
    const space = width - 52
    const sizes = panelSizes(space, width, true, { nav: 1000, info: 1000 })
    assert.ok(space - sizes.nav.width - sizes.info.width >= 480)
    for (const panel of Object.values(sizes)) {
      assert.ok(panel.min <= panel.width && panel.width <= panel.max)
    }
  }
  assert.equal(panelSizes(1100, 1152, true, { info: 650 }).info.width, 436)
  assert.equal(panelSizes(1100, 1152, false, { nav: 400 }).nav.width, 400)
  assert.ok(panelSizes(748, 800, true, { info: 540 }).info.width < 748 - 180)
})

test('guide shortcuts respect IME, search text, menu ownership and focused controls', async () => {
  const { guideShortcut } = await import(moduleUrl(new URL('../src/renderer/src/views/syntax/guideShortcut.ts', import.meta.url)))
  const key = (key, event = {}, state = {}) => guideShortcut({ key, ...event }, { canPick: true, ...state })
  assert.equal(key('f', { ctrlKey: true }), 'search')
  assert.equal(key('b', { ctrlKey: true }), null)
  assert.equal(key('B', { metaKey: true }), null)
  assert.equal(key('C', { ctrlKey: true, shiftKey: true }), 'copy')
  assert.equal(key('Enter', { isComposing: true }), null)
  assert.equal(key('ArrowDown', { defaultPrevented: true }), null)
  assert.equal(key('/', {}, { inSearch: true }), null)
  assert.equal(key('Enter', {}, { canPick: false }), null)
  assert.equal(key('Enter'), 'pick')
  assert.equal(key('ArrowDown'), 'next')
  assert.equal(key('ArrowUp'), 'previous')
  for (const name of ['ArrowDown', 'ArrowUp', 'Escape', 'Enter']) {
    assert.equal(key(name, {}, { filterOpen: true }), null)
  }
})

test('range signs are searchable from the expression chapter and the reference', () => {
  for (const [term, id] of [['渐强', 'crescendo'], ['渐弱', 'diminuendo'], ['八度线', 'octaveLine']]) {
    assert.ok(ids('expression').includes(id))
    assert.ok(ids('ref').includes(id))
    assert.ok(searchGuide(term, 'start').flatMap(group => group.ids).includes(id))
  }
})
