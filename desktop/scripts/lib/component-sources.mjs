import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import ts from 'typescript'
import { parse } from 'vue/compiler-sfc'

/** 静态架构检查读取组件和它实际导入的控制器。行为测试仍直接加载真实模块。 */
export function componentSources(input) {
  const filename = input instanceof URL ? fileURLToPath(input) : input
  const view = fs.readFileSync(filename, 'utf8')
  const { descriptor, errors } = parse(view, { filename })
  if (errors.length) throw errors[0]
  const scripts = [descriptor.scriptSetup.content]
  const styles = descriptor.styles.filter(style => style.src)
    .map(style => fs.readFileSync(path.resolve(path.dirname(filename), style.src), 'utf8'))
  const visited = new Set()
  function visit(file, source) {
    const ast = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TS)
    for (const node of ast.statements) {
      if (!ts.isImportDeclaration(node)) continue
      const name = node.moduleSpecifier.text
      if (!name.startsWith('.') || name.endsWith('.vue')) continue
      const child = path.resolve(path.dirname(file), name + '.ts')
      if (!child.split(path.sep).includes('composables') || visited.has(child) || !fs.existsSync(child)) continue
      visited.add(child)
      const code = fs.readFileSync(child, 'utf8')
      const module = ts.createSourceFile(child, code, ts.ScriptTarget.Latest, true)
      for (const declaration of module.statements) {
        if (ts.isTypeAliasDeclaration(declaration) || ts.isInterfaceDeclaration(declaration)) {
          scripts.push(declaration.getText(module))
        }
        if (!ts.isFunctionDeclaration(declaration) || !declaration.body) continue
        if (!declaration.name?.text.startsWith('use')) {
          scripts.push(declaration.getText(module))
          continue
        }
        scripts.push(declaration.body.statements.map(statement => statement.getText(module)).join('\n'))
      }
      visit(child, code)
    }
  }
  visit(filename, scripts[0])
  return {
    script: scripts.join('\n'),
    source: [view, ...scripts.slice(1), ...styles].join('\n'),
  }
}
