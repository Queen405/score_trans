import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { compileScript, parse } from 'vue/compiler-sfc'

const require = createRequire(import.meta.url)
const root = fileURLToPath(new URL('../../src/renderer/src/', import.meta.url))

/** 每个测试独享模块缓存。只替换传入的依赖，递归装载真实的 TS 和 Vue setup。 */
export function createLoader(overrides = {}) {
  const cache = new Map()
  return function load(relative) {
    const filename = path.resolve(root, relative)
    if (overrides[filename]) return overrides[filename]
    if (cache.has(filename)) return cache.get(filename)
    const text = fs.readFileSync(filename, 'utf8')
    if (filename.endsWith('.json')) {
      const data = JSON.parse(text)
      cache.set(filename, data)
      return data
    }
    const source = filename.endsWith('.vue')
      ? compileScript(parse(text, { filename }).descriptor, { id: filename }).content
      : text
    const compiled = ts.transpileModule(source, {
      compilerOptions: { esModuleInterop: true, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
      fileName: filename,
    }).outputText
    const module = { exports: {} }
    cache.set(filename, module.exports)
    const localRequire = (specifier) => {
      if (overrides[specifier]) return overrides[specifier]
      if (!specifier.startsWith('.')) return require(specifier)
      const resolved = path.resolve(path.dirname(filename), specifier)
      if (path.extname(resolved)) return load(resolved)
      if (fs.existsSync(`${resolved}.ts`)) return load(`${resolved}.ts`)
      return load(path.join(resolved, 'index.ts'))
    }
    new Function('require', 'module', 'exports', compiled)(localRequire, module, module.exports)
    return module.exports
  }
}
