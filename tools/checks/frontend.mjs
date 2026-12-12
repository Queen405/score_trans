// 解析脚本，不加载应用模块。Vue 的行号从脚本内容在原文件中的位置开始计算。
import { createRequire } from 'node:module'
import path from 'node:path'
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'
import { functionMetrics } from './frontend_metrics.mjs'

const require = createRequire(new URL('../../desktop/package.json', import.meta.url))
const ts = require('typescript')
const { parse } = require('vue/compiler-sfc')
const renderer = 'desktop/src/renderer/src/'

function moduleName(node) {
  if (ts.isImportDeclaration(node)) {
    const clause = node.importClause
    const bindings = clause?.namedBindings
    if (clause?.isTypeOnly || (!clause?.name && bindings && ts.isNamedImports(bindings)
      && bindings.elements.length && bindings.elements.every(e => e.isTypeOnly))) return
    return node.moduleSpecifier.text
  }
  if (ts.isExportDeclaration(node) && !node.isTypeOnly) return node.moduleSpecifier?.text
  if (ts.isCallExpression(node) && (node.expression.kind === ts.SyntaxKind.ImportKeyword
    || node.expression.getText() === 'require')) return node.arguments[0]?.text
}

function checkImport(file, layer, target, node, emit) {
  const absolute = target.startsWith('@/') ? renderer + target.slice(2)
    : path.posix.join(path.posix.dirname(file), target)
  const other = absolute.startsWith(renderer) ? absolute.slice(renderer.length).split('/')[0] : ''
  if (/^(node:|electron($|\/)|(?:fs|path|child_process|os|net|worker_threads)($|\/))/.test(target)) {
    emit(node, 'TS-NODE', target)
  }
  const forbidden = {
    api: ['stores', 'views', 'components', 'composables'],
    models: ['stores', 'views', 'components', 'composables', 'api'],
    utils: ['stores', 'components', 'views', 'composables'],
    stores: ['components', 'views'],
  }
  if (forbidden[layer]?.includes(other) ||
    (['api', 'utils', 'models'].includes(layer) && ['pinia', 'naive-ui'].includes(target))) {
    emit(node, 'TS-LAYER', target)
  }
  if (other === 'api' && layer === 'utils') emit(node, 'TS-UTILITY', target)
  if (other === 'api' && file.endsWith('.vue')) emit(node, 'TS-VIEW', target)
}

function exported(node) {
  return node.modifiers?.some(m => m.kind === ts.SyntaxKind.ExportKeyword)
}

function isEndpoint(node) {
  if (exported(node)) return true
  let parent = node.parent
  if (ts.isPropertyAssignment(parent)) parent = parent.parent
  if (ts.isObjectLiteralExpression(parent)) parent = parent.parent
  if (ts.isExportAssignment(parent)) return true
  return ts.isVariableDeclaration(parent) && exported(parent.parent.parent)
}

function functionName(node) {
  if (node.name) return node.name.getText()
  if (node.parent.name) return node.parent.name.getText()
  if (ts.isCallExpression(node.parent)) return node.parent.expression.getText().slice(0, 50) + '()'
  return '<callback>'
}

function isResultPromise(type) {
  if (!ts.isTypeReferenceNode(type) || type.typeName.getText() !== 'Promise') return false
  const result = type.typeArguments?.[0]
  return result && ts.isTypeReferenceNode(result) && result.typeName.getText() === 'ApiResult'
}

function rawResult(value) {
  while (value && (ts.isAwaitExpression(value) || ts.isParenthesizedExpression(value))) {
    value = value.expression
  }
  if (!value || ts.isLiteralExpression(value) || ts.isArrayLiteralExpression(value)
    || [ts.SyntaxKind.NullKeyword, ts.SyntaxKind.TrueKeyword, ts.SyntaxKind.FalseKeyword].includes(value.kind)) return true
  if (ts.isObjectLiteralExpression(value)) {
    return !['data', 'error'].every(key => value.properties.some(p => p.name?.getText() === key))
  }
  if (ts.isCallExpression(value)) {
    const call = value.expression.getText()
    if (call === 'Promise.resolve') return rawResult(value.arguments[0])
    return ['Promise.reject', 'requireData', 'authenticatedFetch'].includes(call)
  }
  return false
}

function requestType(node, emit) {
  if (!node.type) {
    emit(node, 'TS-TYPE')
  } else if (!isResultPromise(node.type)) {
    emit(node, 'TS-RESULT', 'return')
  }
  // 允许在函数内部捕获网络异常并转换为 apiFailure。
  function check(part, caught) {
    if (ts.isFunctionLike(part)) return
    if (ts.isThrowStatement(part) && !caught) emit(part, 'TS-RESULT', 'throw')
    if (ts.isReturnStatement(part) || part === node.body && !ts.isBlock(part)) {
      const value = ts.isReturnStatement(part) ? part.expression : part
      if (rawResult(value)) emit(part, 'TS-RESULT', 'value')
    }
    ts.forEachChild(part, child => check(child,
      caught || Boolean(ts.isTryStatement(part) && part.catchClause && child === part.tryBlock)))
  }
  check(node.body, false)
}

function apiUsage(node, emit, inFunction) {
  if (ts.isIdentifier(node) && ['document', 'localStorage', 'sessionStorage'].includes(node.text)
    && node.parent.name !== node) emit(node, 'TS-DOM', node.text)
  if (!inFunction && ts.isVariableDeclaration(node)
    && !(node.parent.flags & ts.NodeFlags.Const)) emit(node, 'TS-QUEUE', node.name.getText())
  if (ts.isIterationStatement(node, false)) emit(node, 'TS-FLOW', 'loop')
  if (!ts.isCallExpression(node) && !ts.isNewExpression(node)) return
  const callee = node.expression.getText()
  if (/^(?:window\.document\.|(?:window\.)?(?:useMessage|useNotification|alert|confirm|URL\.(?:create|revoke)ObjectURL)$)/.test(callee)) {
    emit(node, 'TS-DOM', callee)
  }
  if (['createKeyedAsyncQueue', 'ref', 'shallowRef', 'reactive', 'defineStore'].includes(callee)
    || !inFunction && ['Map', 'Set', 'AbortController'].includes(callee)) emit(node, 'TS-QUEUE', callee)
  if (['setTimeout', 'setInterval', 'window.setTimeout', 'window.setInterval'].includes(callee)) {
    emit(node, 'TS-FLOW', callee)
  }
}

function script(file, source, offset, findings) {
  const kind = file.endsWith('.tsx') ? ts.ScriptKind.TSX : ts.ScriptKind.TS
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, kind)
  const layer = file.startsWith(renderer) && file.slice(renderer.length).split('/')[0]
  const api = layer === 'api' && !['api/client.ts', 'api/sse.ts'].includes(file.slice(renderer.length))
  const lineOf = pos => tree.getLineAndCharacterOfPosition(pos).line + offset + 1
  const names = []
  function emit(node, rule, detail = '', value = 1) {
    findings.push({ path: file, line: lineOf(node.getStart()), symbol: names.join('.') || '<module>',
      rule, detail, value })
  }
  for (const error of tree.parseDiagnostics) {
    findings.push({ path: file, line: lineOf(error.start), symbol: '<module>', rule: 'PARSE',
      detail: ts.flattenDiagnosticMessageText(error.messageText, ' ') })
  }
  function walk(node, inFunction) {
    const fn = ts.isFunctionLike(node) && node.body
    const scope = fn || ts.isClassDeclaration(node)
    if (scope) names.push(functionName(node))
    if (fn) {
      const endpoint = api && isEndpoint(node)
      if (endpoint) requestType(node, emit)
      functionMetrics(ts, node, endpoint, emit, lineOf)
    }
    if (layer) {
      const target = moduleName(node)
      if (typeof target === 'string') checkImport(file, layer, target, node, emit)
      if (api) apiUsage(node, emit, inFunction)
      if (ts.isCallExpression(node) || ts.isNewExpression(node)) {
        const callee = node.expression.getText()
        if (/(^|\.)(fetch|XMLHttpRequest|EventSource)$/.test(callee)
          && (file !== renderer + 'api/client.ts' || callee.endsWith('EventSource'))) {
          emit(node, 'TS-HTTP', callee)
        }
      }
    }
    if (node.kind === ts.SyntaxKind.AnyKeyword) emit(node, 'TS-ANY')
    ts.forEachChild(node, child => walk(child, Boolean(fn || inFunction)))
    if (scope) names.pop()
  }
  walk(tree, false)
}

export function inspect(file, source) {
  const vue = file.endsWith('.vue')
  const size = source.split(/\r?\n/).length - Number(source.endsWith('\n'))
  const findings = [{ path: file, line: 1, symbol: '<module>', rule: vue ? 'VUE' : 'FILE', value: size }]
  if (vue) {
    const { descriptor, errors } = parse(source, { filename: file })
    for (const e of errors) {
      findings.push({ path: file, line: e.loc?.start.line ?? 1, symbol: '<module>',
        rule: 'PARSE', detail: e.message ?? String(e) })
    }
    for (const block of [descriptor.script, descriptor.scriptSetup]) {
      if (block) script(file, block.content, block.loc.start.line - 1, findings)
    }
  } else {
    script(file, source, 0, findings)
  }
  return findings
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const files = JSON.parse(readFileSync(0, 'utf8'))
  const result = files.map(group => Object.entries(group).flatMap(([file, source]) => inspect(file, source)))
  process.stdout.write(JSON.stringify(result))
}
