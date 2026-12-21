import { readFileSync, readdirSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { defineConfig, externalizeDepsPlugin } from 'electron-vite'
import { normalizePath, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

// These exact npm distributions omit the license file. Recheck upstream on
// version changes. The icon components and their artwork have separate notices.
const bundledLicenses = new Map<string, string[]>([
  ['@css-render/plugin-bem@0.15.14', ['css-render.txt']],
  ['@css-render/vue3-ssr@0.15.14', ['css-render.txt']],
  ['css-render@0.15.14', ['css-render.txt']],
  ['@vicons/ionicons5@0.12.0', ['mit-07akioni.txt', 'ionicons.txt']],
  ['vdirs@0.1.8', ['mit-07akioni.txt']],
])

function dependencyNotice(root: string): string {
  const pkg = JSON.parse(readFileSync(join(root, 'package.json'), 'utf8'))
  const id = pkg.name + '@' + pkg.version
  const names = readdirSync(root, { withFileTypes: true })
    .filter(file => file.isFile() && /^(licen[cs]e|notice|copying)([.-]|$)/i.test(file.name))
    .map(file => file.name)
    .sort()
  const texts = names.map(name => readFileSync(join(root, name), 'utf8').trim())
  if (pkg.license === 'MIT') {
    for (const name of bundledLicenses.get(id) ?? []) {
      texts.push(readFileSync(resolve(__dirname, 'licenses', name), 'utf8').trim())
    }
    if (!texts.some(text => /permission\s+is\s+hereby\s+granted/i.test(text))) {
      throw new Error('Missing MIT license text for ' + id)
    }
  }
  if (!texts.some(Boolean)) throw new Error('Missing license text for ' + id)
  return [id + ' (' + pkg.license + ')', ...texts].join('\n')
}

// The packaged app has no copy of node_modules. Preserve the notices for
// dependencies actually used in each Vite bundle, including transitive ones.
function bundledNotices(entry: 'main' | 'preload' | 'renderer'): Plugin {
  return {
    name: 'bundled-notices',
    apply: 'build',
    generateBundle(_, bundle) {
      const roots = new Set<string>()
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== 'chunk') continue
        for (const id of chunk.moduleIds) {
          if (id.startsWith('\0')) continue
          const root = normalizePath(id).match(/^(.+\/node_modules\/(?:@[^/]+\/)?[^/]+)\//)?.[1]
          if (root) roots.add(root)
        }
      }
      const notices = Array.from(roots, dependencyNotice)
      // 预加载层只使用 Electron 内建接口时，明确标记零依赖，避免与丢失声明混淆。
      if (entry === 'preload' && !roots.size) {
        notices.push('Score Trans preload\nNo third-party npm packages are bundled in this entry.')
      }
      this.emitFile({ type: 'asset', fileName: 'NOTICES.txt', source: notices.sort().join('\n\n') })
    },
  }
}

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin(), bundledNotices('main')],
  },
  preload: {
    plugins: [externalizeDepsPlugin(), bundledNotices('preload')],
  },
  renderer: {
    root: resolve('src/renderer'),
    build: {
      rollupOptions: {
        input: resolve('src/renderer/index.html'),
      },
    },
    plugins: [vue(), bundledNotices('renderer')],
  },
})
