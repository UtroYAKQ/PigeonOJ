/**
 * 轻量 Markdown 渲染：首页公告等纯文本场景。
 *
 * 不含 KaTeX / highlight.js，避免首屏为一条公告加载数学公式与语法高亮链路；
 * 题面 / 题解等需要公式与代码高亮的场景仍使用 utils/markdown.ts。
 */
import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

import { siteImageUrl } from './image'

const md = new MarkdownIt({ html: false, linkify: true, breaks: false })

interface ImageToken {
  attrGet(name: string): unknown
  attrSet(name: string, value: string): void
}

function applyImageAttrs(token: ImageToken): void {
  const src = token.attrGet('src')
  if (src) token.attrSet('src', siteImageUrl(String(src), 960))
  token.attrSet('loading', 'lazy')
  token.attrSet('decoding', 'async')
}

const defaultImage =
  md.renderer.rules.image ??
  ((tokens, idx, options, env, self) => self.renderToken(tokens, idx, options))

md.renderer.rules.image = (tokens, idx, options, env, self) => {
  applyImageAttrs(tokens[idx])
  return defaultImage(tokens, idx, options, env, self)
}

export function renderMarkdownLite(source: string | null | undefined): string {
  if (!source) return ''
  return DOMPurify.sanitize(md.render(source), {
    ALLOWED_ATTR: ['href', 'title', 'alt', 'src', 'class', 'loading', 'decoding'],
    FORBID_TAGS: ['style', 'form', 'input', 'iframe', 'script'],
  })
}