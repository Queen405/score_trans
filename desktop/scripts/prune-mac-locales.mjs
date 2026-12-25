import { readdir, realpath, rm, stat } from 'node:fs/promises'
import { join, sep } from 'node:path'

// electron-builder 26 treats a bare electronLanguages entry as a prefix: `en`
// also keeps regional variants such as `en_GB`. Enforce the exact configured
// set in the app's .lproj markers and Electron Framework's Chromium packs.
async function pruneUnconfigured(resources, keep) {
  const entries = await readdir(resources, { withFileTypes: true })
  for (const entry of entries) {
    if (!entry.isDirectory() || !entry.name.endsWith('.lproj')) continue
    if (keep.includes(entry.name.slice(0, -'.lproj'.length))) continue
    await rm(join(resources, entry.name), { recursive: true, force: true })
  }
}

export async function afterPack({ electronPlatformName, appOutDir, packager }) {
  if (electronPlatformName !== 'darwin') return
  const keep = packager.platformSpecificBuildOptions.electronLanguages
  if (!Array.isArray(keep) || !keep.length) throw new Error('Missing mac.electronLanguages')
  const output = await realpath(appOutDir)
  const contents = join(output, `${packager.appInfo.productFilename}.app`, 'Contents')
  const appResources = await realpath(join(contents, 'Resources'))
  const framework = await realpath(join(contents,
    'Frameworks/Electron Framework.framework/Versions/A/Resources'))
  for (const resources of [appResources, framework]) {
    if (!resources.startsWith(output + sep)) throw new Error('Resources outside build output')
  }
  // Validate the required Chromium packs before changing either directory.
  for (const language of keep) {
    const file = join(framework, language + '.lproj', 'locale.pak')
    const info = await stat(file)
    if (!info.isFile() || !info.size) throw new Error(`Invalid language pack: ${file}`)
  }
  await pruneUnconfigured(appResources, keep)
  await pruneUnconfigured(framework, keep)
}
