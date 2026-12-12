import fs from 'node:fs'
import path from 'node:path'
import ts from 'typescript'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const rendererRoot = path.resolve(here, '../../src/renderer/src')

function transpile(file) {
  return ts.transpileModule(fs.readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
    fileName: file,
  }).outputText
}

function url(code) {
  return `data:text/javascript;base64,${Buffer.from(code).toString('base64')}`
}

export const noticeUrl = url(transpile(path.join(rendererRoot, 'i18n/notice.ts')))

function loadCatalog(locale) {
  return Promise.all(['app','common','components','convert','recognize','runtime','settings','syntax'].map(async name => {
    const leaf = await import(url(transpile(path.join(rendererRoot, `i18n/locales/${locale}/${name}.ts`))))
    return [name, leaf.default]
  })).then(Object.fromEntries)
}

// Use the actual formatter and both catalogs. Only the Electron and UI bootstraps are stubbed.
const source = transpile(path.join(rendererRoot, 'i18n/index.ts'))
  .replace("from 'vue'", `from '${url('export const ref=value=>({value}),computed=fn=>({get value(){return fn()}})')}'`)
  .replace("from 'naive-ui'", `from '${url('export const zhCN={},enUS={},dateZhCN={},dateEnUS={}')}'`)
  .replace("from './messages.json'", `from '${url('export default '+fs.readFileSync(path.join(rendererRoot,'i18n/messages.json'),'utf8'))}'`)
  .replace("from './locales/zh-CN'", `from '${url('export default '+JSON.stringify(await loadCatalog('zh-CN')))}'`)
  .replace("from './locales/en-US'", `from '${url('export default '+JSON.stringify(await loadCatalog('en-US')))}'`)
  .replace('ref(loadLocale())', "ref('zh-CN')")

export const i18nStubUrl = url(source)

export const apiClientUrl = url(transpile(path.join(rendererRoot, 'api/client.ts'))
  .replace("from '../i18n'", `from '${i18nStubUrl}'`)
  .replace("from '../i18n/notice'", `from '${noticeUrl}'`))
