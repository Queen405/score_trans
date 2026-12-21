import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'

const here = path.dirname(fileURLToPath(import.meta.url))
const sourcePath = path.resolve(here, '../src/renderer/src/utils/jianpuLayout.ts')
const compiled = ts.transpileModule(fs.readFileSync(sourcePath, 'utf8'), {
  compilerOptions: {
    module: ts.ModuleKind.ES2022,
    target: ts.ScriptTarget.ES2022,
  },
  fileName: sourcePath,
}).outputText
const layout = await import(
  `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
)

test('layout key is stable and ordered by render meaning', () => {
  assert.equal(layout.jianpuLayoutKey(67, 92, 90, 100, false, 0), 's67:92:90:100:0:a')
  assert.equal(layout.jianpuLayoutKey(75, 88, 85, 120, false, 4), 's75:88:85:120:0:4')
  assert.equal(layout.jianpuLayoutKey(67, 92, 90, 100, true, 0), 's67:92:90:100:1:a')
  assert.equal(
    layout.jianpuLayoutKey(67, 92, 90, 100, false, 4, '10:7:12:12:5:2'),
    's67:92:90:100:0:4:10:7:12:12:5:2',
  )
  assert.equal(
    layout.jianpuLayoutKey(67, 92, 90, 100, false, 4, '10:7:12:12:5:2:120:80:130:110'),
    's67:92:90:100:0:4:10:7:12:12:5:2:120:80:130:110',
  )
  assert.equal(
    layout.jianpuLayoutKey(67, 92, 90, 100, false, 4, '10:7:12:12:5:2:100:100:100:100:150:125:110:90'),
    's67:92:90:100:0:4:10:7:12:12:5:2:100:100:100:100:150:125:110:90',
  )
})

test('missing or different layout keys make cached A4 output stale', () => {
  assert.equal(layout.isRenderLayoutStale('', '67:92:90:100'), true)
  assert.equal(layout.isRenderLayoutStale('75:88:85:100', '67:92:90:100'), true)
  assert.equal(layout.isRenderLayoutStale('67:92:90', '67:92:90:100'), true)
  assert.equal(layout.isRenderLayoutStale('67:92:90:100', '67:92:90:100'), false)
})

const baseConfig = {
  jianpu_content_scale_percent: 100,
  jianpu_system_gap_percent: 40,
  jianpu_short_note_gap_percent: 20,
  jianpu_beat_gap_percent: 100,
  jianpu_break_beams_at_beat: true,
  jianpu_measures_per_system: 0,
  jianpu_balance_systems: true, jianpu_page_fill_percent: 90,
  jianpu_margin_top_mm: 8,
  jianpu_margin_bottom_mm: 5,
  jianpu_margin_left_mm: 10,
  jianpu_margin_right_mm: 10,
  jianpu_header_gap_mm: 3,
  jianpu_footer_protection_mm: 2,
  jianpu_note_font: 'arimo',
  jianpu_note_weight: 700,
  jianpu_note_size_percent: 100,
  jianpu_lyric_size_percent: 100,
  jianpu_title_size_percent: 100,
  jianpu_annotation_size_percent: 100,
  jianpu_part_gap_percent: 75,
  jianpu_voice_gap_percent: 80,
  jianpu_lyric_line_gap_percent: 90,
  jianpu_lyric_note_gap_percent: 90,
}

test('typography and spacing controls retain their base values across overall scale changes', () => {
  for (const scale of [25, 50, 88, 100, 150]) {
    const config = { ...baseConfig, jianpu_content_scale_percent: scale }
    const distance = field => layout.jianpuLayoutDistance(config, field)
    assert.equal(distance('jianpu_note_size_percent').value, 13.52)
    assert.equal(distance('jianpu_note_size_percent').unit, 'pt')
    assert.equal(distance('jianpu_short_note_gap_percent').value, 3.15)
    assert.equal(distance('jianpu_beat_gap_percent').value, 7.32)
    assert.equal(distance('jianpu_beat_gap_percent').unit, 'px')
    assert.equal(layout.jianpuGapPixels(config, 'jianpu_system_gap_px'), 2.70)
    config.jianpu_measures_per_system = 8
    assert.equal(distance('jianpu_short_note_gap_percent').value, 0.5)
    assert.equal(distance('jianpu_beat_gap_percent').value, 1.46)
  }
})

test('displayed lengths round-trip to the original layout percentages', () => {
  for (const scale of [25, 65, 88, 100, 150]) {
    for (const measures of [0, 5, 6, 7, 8]) {
      const config = {
        ...baseConfig,
        jianpu_content_scale_percent: scale,
        jianpu_note_size_percent: 70,
        jianpu_measures_per_system: measures,
      }
      for (const [field, { min, max }] of Object.entries(layout.jianpuDistanceFields)) {
        for (let percent = min; percent <= max; percent++) {
          const { value } = layout.jianpuLayoutDistance(config, field, percent)
          assert.equal(layout.jianpuPercentFromDistance(config, field, value), percent, field)
        }
      }
    }
  }
})

test('complete layout config produces the same key as positional inputs', () => {
  assert.equal(
    layout.jianpuLayoutConfigKey(baseConfig),
    '88:40:20:100:1:a:8:5:10:10:3:2:100:100:100:100:75:80:90:90',
  )
  assert.equal(
    layout.jianpuLayoutConfigKey({
      ...baseConfig,
      jianpu_content_scale_percent: 76,
      jianpu_margin_top_mm: 12.5,
      jianpu_measures_per_system: 8,
    }),
    's76:40:20:100:1:8:12.5:5:10:10:3:2:100:100:100:100:75:80:90:90',
  )
})

test('changing the note font invalidates cached A4 output', () => {
  const previousKey = layout.jianpuLayoutConfigKey(baseConfig)
  const nextKey = layout.jianpuLayoutConfigKey({ ...baseConfig, jianpu_note_font: 'arial' })
  assert.equal(nextKey, previousKey + ':font-arial')
  assert.equal(layout.isRenderLayoutStale(previousKey, nextKey), true)
})

test('changing digit weight invalidates cached A4 output', () => {
  const before = layout.jianpuLayoutConfigKey(baseConfig)
  const regular = { ...baseConfig, jianpu_note_weight: 400 }
  const after = layout.jianpuLayoutConfigKey(regular)
  assert.equal(after, before + ':note-regular')
  assert.equal(layout.isRenderLayoutStale(before, after), true)
  const custom = { ...baseConfig, jianpu_note_weight: 520 }
  assert.equal(layout.jianpuLayoutConfigKey(custom), before + ':note-weight-520')
  assert.equal(layout.resolveJianpuLayoutConfig(custom, { ...baseConfig, jianpu_note_weight: 400 }).jianpu_note_weight, 400)
  const serif = { ...baseConfig, jianpu_note_font: 'noto-serif' }
  assert.equal(layout.jianpuLayoutConfigKey(serif), before + ':font-noto-serif:note-weight-700')
  assert.equal(layout.jianpuLayoutConfigKey({ ...serif, jianpu_note_weight: 550 }), before + ':font-noto-serif:note-weight-550')
})

test('batch override wins as a complete cloned config and null follows global', () => {
  const override = { ...baseConfig, jianpu_title_size_percent: 130 }
  const resolved = layout.resolveJianpuLayoutConfig(baseConfig, override)
  assert.deepEqual(resolved, override)
  assert.notEqual(resolved, override)
  resolved.jianpu_title_size_percent = 90
  assert.equal(override.jianpu_title_size_percent, 130)
  assert.deepEqual(layout.resolveJianpuLayoutConfig(baseConfig, null), baseConfig)
})

test('older layouts default to balanced and exact spacing has a separate cache key', () => {
  const { jianpu_balance_systems, ...legacy } = baseConfig
  assert.equal(layout.cloneJianpuLayoutConfig(legacy).jianpu_balance_systems, true)
  const precise = { ...baseConfig, jianpu_balance_systems: false }
  assert.equal(layout.jianpuLayoutConfigKey(precise), layout.jianpuLayoutConfigKey(legacy) + ':precise')
})

test('legacy pixel display depends on its old layout and editing converts only one gap', () => {
  assert.equal(layout.jianpuGapPixels(baseConfig, 'jianpu_system_gap_px'), 2.70)
  const fixed = { ...baseConfig, jianpu_measures_per_system: 4 }
  assert.equal(layout.jianpuGapPixels(fixed, 'jianpu_system_gap_px'), 6.05)
  const mixed = layout.cloneJianpuLayoutConfig({
    ...fixed, jianpu_system_gap_px: 0, jianpu_part_gap_px: null, jianpu_balance_systems: false,
  })
  assert.equal(layout.jianpuGapPixels(mixed, 'jianpu_system_gap_px'), 0)
  assert.deepEqual(layout.pickJianpuGapPixels(mixed), { jianpu_system_gap_px: 0 })
  const key = layout.jianpuLayoutConfigKey(mixed)
  assert.equal(key, '88:px0:20:100:1:4:8:5:10:10:3:2:100:100:100:100:75:80:90:90:precise')
  assert.equal(layout.jianpuLayoutConfigKey({ ...mixed, jianpu_system_gap_percent: 90 }), key)
})

test('publication reuse requires matching numbering, key and accidental mode', () => {
  const settings = { measureNumberMode: 'all', targetKey: 'C', accidentalMode: 'auto' }
  const a = layout.publicationKey(baseConfig, settings, 1)
  assert.equal(a, layout.publicationKey({ ...baseConfig }, settings, 1))
  for (const changed of [{ measureNumberMode: 'none' }, { measureNumberMode: 'row_start' },
    { targetKey: 'D' }, { accidentalMode: 'flat' }, { polyphonyMode: 'preserve' }]) {
    assert.notEqual(a, layout.publicationKey(baseConfig, { ...settings, ...changed }, 1))
  }
  assert.notEqual(a, layout.publicationKey(baseConfig, settings, 2))
  for (const [value, expected] of [[0.0000001, '0.0000001'], [8.1234567, '8.1234567']]) {
    assert.equal(layout.jianpuLayoutConfigKey({ ...baseConfig, jianpu_margin_top_mm: value }).split(':')[6], expected)
  }
})

test('page fill defaults to 90 and only changes the balanced layout key', () => {
  const { jianpu_page_fill_percent, ...old } = baseConfig
  assert.equal(layout.cloneJianpuLayoutConfig(old).jianpu_page_fill_percent, 90)
  const key = layout.jianpuLayoutConfigKey
  assert.notEqual(key(old), key({ ...old, jianpu_page_fill_percent: 75 }))
  const exact = { ...old, jianpu_balance_systems: false }
  assert.equal(key(exact), key({ ...exact, jianpu_page_fill_percent: 75 }))
})
