import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

function compile(name) {
  const path = new URL('../src/renderer/src/utils/' + name + '.ts', import.meta.url)
  return ts.transpileModule(readFileSync(path, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText
}

const url = source => 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
const { measureEditorTokens } = await import(url(
  compile('measureEditor').replace("'./jianpuSyntax'", "'" + url(compile('jianpuSyntax')) + "'"),
))

test('highlighting keeps the exact source, including invalid input, whitespace and newlines', () => {
  const cases = [
    'q5,, q5, q6, q4, |', 'q[1+3+5] $123$ 0 |', " \t(1' 2)  // note\n\n3,  4\n",
    '1 2 & q3 q4 |\n/L: 我 们 /\n', '<script> // 中文', 'q[1+', '',
  ]
  for (const text of cases) {
    assert.equal(measureEditorTokens(text).map(item => item.text).join(''), text)
  }
  const kinds = text => measureEditorTokens(text).filter(t => t.type !== 'plain').map(t => t.type)
  assert.deepEqual(kinds('q5,, |'), ['duration', 'note', 'octave', 'barline'])
  assert.deepEqual(kinds('qs1 qf2 tqs3 tqf4'), ['note', 'note', 'note', 'note'])
})
