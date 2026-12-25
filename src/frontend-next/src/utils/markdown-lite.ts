/**
 * 轻量 Markdown 渲染：首页公告等纯文本场景。
 *
 * 不含 KaTeX / highlight.js，避免首屏为一条公告加载数学公式与语法高亮链路；
 * 题面 / 题解等需要公式与代码高亮的场景仍使用 utils/markdown.ts。
 */
import DOMPurify from 'dompurify'
import MarkdownIt from 'markdown-it'

import { installImageRule } from './markdownImages'

const md = new MarkdownIt({ html: false, linkify: true, breaks: false })

installImageRule(md)

export function renderMarkdownLite(source: string | null | undefined): string {
  if (!source) return ''
  return DOMPurify.sanitize(md.render(source), {
    ALLOWED_ATTR: ['href', 'title', 'alt', 'src', 'class', 'loading', 'decoding'],
    FORBID_TAGS: ['style', 'form', 'input', 'iframe', 'script'],
  })
}