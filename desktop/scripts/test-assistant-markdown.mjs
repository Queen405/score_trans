import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import ts from 'typescript'

const path = new URL('../src/renderer/src/utils/assistantMarkdown.ts', import.meta.url)
const { outputText } = ts.transpileModule(readFileSync(path, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2022 },
  fileName: path.pathname,
})
const bundled = outputText
  .replace("from 'micromark'", "from '" + import.meta.resolve('micromark') + "'")
  .replace("from 'micromark-extension-gfm'", "from '" + import.meta.resolve('micromark-extension-gfm') + "'")
const { renderAssistantMarkdown } = await import(
  'data:text/javascript;base64,' + Buffer.from(bundled).toString('base64')
)

test('assistant Markdown renders headings, quotes, nested lists, tasks and strikethrough', () => {
  const html = renderAssistantMarkdown([
    '#### 四级标题',
    '',
    '普通标题',
    '---',
    '',
    '> 引用',
    '',
    '- 父项',
    '  1. 子项',
    '- [x] 已办',
    '',
    '~~划掉~~',
    '',
    '---',
    '',
  ].join('\n'), 'answer')
  assert.match(html, /<h4>四级标题<\/h4>/)
  assert.match(html, /<h2>普通标题<\/h2>/)
  assert.match(html, /<blockquote>\s*<p>引用<\/p>\s*<\/blockquote>/)
  assert.match(html, /<li>父项\s*<ol>\s*<li>子项<\/li>/)
  assert.match(html, /<input type="checkbox" disabled="" checked="" \/> 已办/)
  assert.match(html, /<del>划掉<\/del>/)
  assert.equal((html.match(/<hr \/>/g) ?? []).length, 1)
})

test('assistant Markdown keeps code and raw HTML literal while preserving real table cells', () => {
  const backticks = String.fromCharCode(96)
  const html = renderAssistantMarkdown([
    '~~~jianpu',
    '1=C',
    '',
    '---',
    '1 < 2',
    '~~~',
    '',
    '原样显示 ' + backticks + '1---' + backticks,
    '',
    '| 姓名 | 符号 |',
    '| --- | --- |',
    '| 测试 | a\\|b |',
    '',
    '<hr>',
  ].join('\n'), 'answer')
  assert.match(html, /<pre><code class="language-jianpu">1=C\n\n---\n1 &lt; 2\n<\/code><\/pre>/)
  assert.match(html, /<code>1---<\/code>/)
  assert.match(html, /<div class="ai-table"><table>/)
  assert.match(html, /<td>a\|b<\/td>/)
  assert.match(html, /&lt;hr&gt;/)
  assert.doesNotMatch(html, /<hr\b/)
})

test('assistant Markdown opens public web links externally and leaves unsupported destinations inert', () => {
  const html = renderAssistantMarkdown([
    '[引用链接][source]',
    '',
    '[source]: https://example.com/read',
    '',
    'https://example.com/auto',
    '',
    '![预览](https://example.com/score.png)',
    '',
    '[本地文件](file:///score.txt) [相对路径](/settings)',
    '',
    '![本地图片](file:///score.png)',
  ].join('\n'), 'answer')
  assert.match(html, /href="https:\/\/example.com\/read" target="_blank" rel="noreferrer noopener"/)
  assert.match(html, /href="https:\/\/example.com\/auto" target="_blank" rel="noreferrer noopener"/)
  assert.match(html, /<img src="https:\/\/example.com\/score.png" loading="lazy" referrerpolicy="no-referrer" alt="预览"/)
  assert.match(html, /<a>本地文件<\/a> <a>相对路径<\/a>/)
  assert.match(html, /<img alt="本地图片"/)
})

test('assistant Markdown keeps soft line endings and avoids duplicate hard breaks', () => {
  const html = renderAssistantMarkdown('第一行\n第二行  \n第三行', 'answer')
  assert.match(html, /<p>第一行\n第二行<br \/>第三行<\/p>/)
})

test('assistant Markdown scopes footnote links and labels to each message block', () => {
  const markdown = '注释[^note]\n\n[^note]: 脚注正文'
  const first = renderAssistantMarkdown(markdown, 'left')
  const second = renderAssistantMarkdown(markdown, 'right')
  assert.match(first, /href="#ai-md-left-fn-note" id="ai-md-left-fnref-note"/)
  assert.match(first, /id="ai-md-left-footnote-label"/)
  assert.match(first, /aria-describedby="ai-md-left-footnote-label"/)
  assert.match(second, /href="#ai-md-right-fn-note"/)
  assert.doesNotMatch(second, /ai-md-left/)
})
