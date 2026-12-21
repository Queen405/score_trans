import assert from 'node:assert/strict'
import test from 'node:test'
import { createLoader } from './lib/load-source.mjs'

const { resolveUpdate } = createLoader({
  electron: { app: {} },
  './locale': { t: key => key },
})('../../main/updater.ts')

const complete = { version: '1.2.10', url: 'https://example.test/score.exe', urlMac: 'https://example.test/score.dmg' }

test('desktop update selects only the current platform', () => {
  for (const [platform, field] of [['win32', 'url'], ['darwin', 'urlMac']]) {
    const result = resolveUpdate(complete, '1.2.9', platform)
    assert.equal(result.downloadUrl, complete[field])
    assert.equal(result.hasUpdate, true)
    for (const value of [undefined, '', 42, 'bad', complete[field === 'url' ? 'urlMac' : 'url']]) {
      const wrong = resolveUpdate({ ...complete, [field]: value }, '1.2.9', platform)
      assert.equal(wrong.hasUpdate, false)
      assert.equal(wrong.downloadUrl, null)
    }
  }
})

test('desktop version comparison rejects malformed input, equality and downgrades', () => {
  for (const version of ['1.2.3text', '1.0', 'abc', '1.2.9', '1.2.8', '', null]) {
    assert.equal(resolveUpdate({ ...complete, version }, '1.2.9', 'win32').hasUpdate, false)
  }
  assert.equal(resolveUpdate(null, '1.2.9', 'win32').downloadUrl, null)
  assert.equal(resolveUpdate({ ...complete, version: '9007199254740993.0.0' }, '9007199254740992.0.0', 'win32').hasUpdate, true)
})
