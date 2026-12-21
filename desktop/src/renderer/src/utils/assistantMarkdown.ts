import { micromark } from 'micromark'
import { gfm, gfmHtml } from 'micromark-extension-gfm'

const markdownExtensions = [gfm({ singleTilde: false })]
const externalUrl = /^https?:\/\//i

export function renderAssistantMarkdown(source: string, instanceId: string): string {
  if (!source.trim()) return ''
  const prefix = `ai-md-${instanceId.replace(/[^A-Za-z0-9_-]/g, '')}-`

  // micromark escapes raw HTML before these adjustments to its generated markup.
  return micromark(source, {
    extensions: markdownExtensions,
    htmlExtensions: [gfmHtml({ clobberPrefix: prefix })],
  })
    .replace(/<br \/>\r?\n/g, '<br />')
    .replace(/<a href="([^"]*)"/g, (tag: string, href: string) => {
      if (externalUrl.test(href)) return `${tag} target="_blank" rel="noreferrer noopener"`
      return href.startsWith(`#${prefix}`) ? tag : '<a'
    })
    .replace(/<img src="([^"]*)"/g, (tag: string, src: string) =>
      externalUrl.test(src) ? `${tag} loading="lazy" referrerpolicy="no-referrer"` : '<img',
    )
    .replace('<h2 id="footnote-label"', `<h2 id="${prefix}footnote-label"`)
    .replaceAll('aria-describedby="footnote-label"', `aria-describedby="${prefix}footnote-label"`)
    .replaceAll('<table>', '<div class="ai-table"><table>')
    .replaceAll('</table>', '</table></div>')
}
