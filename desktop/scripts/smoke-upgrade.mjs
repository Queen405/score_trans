/** Use the same isolated desktop profile on both sides of an installer upgrade. */
import assert from 'node:assert/strict'
import { join, resolve } from 'node:path'
import { readFile, writeFile, mkdir } from 'node:fs/promises'
import { _electron as electron } from 'playwright-core'

const [exe, directory, version, phase] = process.argv.slice(2)
const root = resolve(directory)
assert.ok(['seed', 'verify', 'restart'].includes(phase))
const config = join(root, 'electron', 'storage-paths.json')
const dataDir = join(root, '乐谱 Data')
const cacheDir = join(root, '缓存 Cache')
if (phase === 'seed') {
  await mkdir(join(root, 'electron'), { recursive: true })
  await mkdir(dataDir)
  await mkdir(cacheDir)
  await writeFile(config, JSON.stringify({ dataDir, cacheDir }))
}
const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('SCORE_TRANS_') && !['GITHUB_TOKEN', 'GH_TOKEN'].includes(key)))
env.SCORE_TRANS_ELECTRON_USER_DATA_DIR = join(root, 'electron')
env.SCORE_TRANS_UPDATE_MANIFEST_URL = 'http://127.0.0.1:9/latest.json'
const application = await electron.launch({ executablePath: resolve(exe), env, timeout: 60000 })
try {
  const page = await application.firstWindow({ timeout: 60000 })
  await page.locator('.app-shell').waitFor({ timeout: 30000 })
  assert.equal(await page.evaluate(() => window.api.getVersion()), version)
  const paths = await page.evaluate(() => window.api.getStoragePaths())
  assert.equal(paths.dataDir, dataDir)
  assert.equal(paths.cacheDir, cacheDir)
  const result = await page.evaluate(async (id) => {
    const { baseURL, token } = await window.api.getBackendConnection()
    const request = async (route, body) => {
      const res = await fetch(baseURL + route, {
        method: body ? 'POST' : 'GET', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
      })
      if (!res.ok) throw new Error(route + ' ' + res.status)
      return res
    }
    const engines = await (await request('/settings/engines')).json()
    const file = id || (await (await request('/render/jianpu-text-svg', { jianpu_text: '1=C\n4/4\n1 2 3 4 |' })).json()).svg_file_id
    return { file, svg: await (await request('/files/' + file)).text(), engines: engines.installed }
  }, phase === 'seed' ? '' : await readFile(join(root, 'file-id'), 'utf8'))
  assert.match(result.svg, /<svg/)
  if (phase === 'seed') {
    await writeFile(join(root, 'file-id'), result.file)
    await writeFile(join(root, 'original.svg'), result.svg)
  } else {
    assert.deepEqual(Object.keys(result.engines).sort(), ['audiveris', 'copista-cpu', 'copista-cuda'])
    assert.equal(result.svg, await readFile(join(root, 'original.svg'), 'utf8'))
    const list = await page.evaluate(() => window.api.backups('list'))
    assert.equal(list.entries.filter(item => item.kind === 'upgrade').length, 1)
    if (phase === 'verify') {
      const saved = await page.evaluate(() => window.api.backups('manual'))
      assert.equal(saved.entries[0].kind, 'manual')
    }
  }
  console.log(JSON.stringify({ version, phase, engines: result.engines, svgLength: result.svg.length }))
} finally {
  await application.close()
}
