import { readdir, realpath, rmdir, stat, unlink } from 'node:fs/promises'
import { join, sep } from 'node:path'

// electron-builder's electronLanguages cleanup removes unwanted .lproj entries
// from the app and Electron Framework Resources. Verify the configured language
// packs and remove any remaining unconfigured translations before DMG creation.
export async function afterPack({ electronPlatformName, appOutDir, packager }) {
  if (electronPlatformName !== 'darwin') return
  const keep = packager.platformSpecificBuildOptions.electronLanguages
  if (!Array.isArray(keep) || !keep.length) throw new Error('Missing mac.electronLanguages')
  const output = await realpath(appOutDir)
  const resources = await realpath(join(output, `${packager.appInfo.productFilename}.app`,
    'Contents/Frameworks/Electron Framework.framework/Versions/A/Resources'))
  if (!resources.startsWith(output + sep)) throw new Error('Framework outside build output')
  const entries = await readdir(resources, { withFileTypes: true })
  for (const language of keep) {
    const file = join(resources, language + '.lproj', 'locale.pak')
    const info = await stat(file)
    if (!info.isFile() || !info.size) throw new Error(`Invalid language pack: ${file}`)
  }
  for (const entry of entries) {
    if (!entry.isDirectory() || !entry.name.endsWith('.lproj')) continue
    if (keep.includes(entry.name.slice(0, -'.lproj'.length))) continue
    const dir = join(resources, entry.name)
    await unlink(join(dir, 'locale.pak'))
    await rmdir(dir)
  }
}
