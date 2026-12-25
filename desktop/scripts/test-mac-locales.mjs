import assert from 'node:assert/strict'
import { mkdir, mkdtemp, readdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { afterPack } from './prune-mac-locales.mjs'

test('mac packaging keeps only configured app and Chromium translations', async t => {
  const appOutDir = await mkdtemp(join(tmpdir(), 'score-trans-locales-'))
  t.after(() => rm(appOutDir, { recursive: true, force: true }))
  const context = {
    appOutDir, electronPlatformName: 'darwin',
    packager: {
      appInfo: { productFilename: 'Score Trans' },
      platformSpecificBuildOptions: { electronLanguages: ['en', 'zh_CN'] },
    },
  }
  const contents = join(appOutDir, 'Score Trans.app/Contents')
  const appResources = join(contents, 'Resources')
  for (const locale of ['en', 'en_GB', 'fr', 'zh_CN']) {
    const dir = join(appResources, locale + '.lproj')
    await mkdir(dir, { recursive: true })
    await writeFile(join(dir, 'InfoPlist.strings'), locale)
  }
  await writeFile(join(appResources, 'app.asar'), 'app')
  const root = join(contents, 'Frameworks/Electron Framework.framework/Versions/A/Resources')
  for (const locale of ['en', 'fr', 'zh_CN', 'fr_FEMININE']) {
    const dir = join(root, locale + '.lproj')
    await mkdir(dir, { recursive: true })
    await writeFile(join(dir, 'locale.pak'), locale)
  }
  await writeFile(join(root, 'resources.pak'), 'data')
  const chinese = join(root, 'zh_CN.lproj/locale.pak')
  await writeFile(chinese, '')
  await assert.rejects(afterPack(context), /Invalid language pack/)
  assert.ok((await readdir(root)).includes('fr.lproj'))
  assert.ok((await readdir(appResources)).includes('fr.lproj'))
  await writeFile(chinese, 'zh_CN')
  await afterPack(context)
  assert.deepEqual((await readdir(root)).sort(), ['en.lproj', 'resources.pak', 'zh_CN.lproj'])
  assert.deepEqual((await readdir(appResources)).sort(), ['app.asar', 'en.lproj', 'zh_CN.lproj'])
})

test('Windows packaging needs no macOS framework', async () => {
  await afterPack({ electronPlatformName: 'win32' })
})
