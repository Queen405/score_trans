import { readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { spawnSync } from 'node:child_process'

// These files have separate execution requirements and dedicated commands.
const excluded = new Set([
  'test-cos-sdk.mjs', // Real COS credentials and network access; manual only.
  'test-file-cache.mjs', // Electron fixture; pnpm test:file-cache.
  'test-release-cos.mjs', // Release tools; pnpm test:release-tools.
])

const files = readdirSync(new URL('.', import.meta.url))
  .filter((name) => /^test-.*\.mjs$/.test(name) && !excluded.has(name))
  .sort()
  .map((name) => fileURLToPath(new URL(name, import.meta.url)))

if (files.length === 0) throw new Error('No frontend unit tests found')
const result = spawnSync(process.execPath, ['--test', ...files], { stdio: 'inherit' })
if (result.error) throw result.error
process.exitCode = result.status ?? 1
