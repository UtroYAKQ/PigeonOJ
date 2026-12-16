/**
 * Markdown 渲染：题面 / 输入输出说明 / 题解均为 Markdown（docs/contracts.md §7.1）。
 * 默认 html:false（用户内容）；题面等受管内容可开启 allowHtml，并统一经 DOMPurify 白名单过滤。
 * 数学公式经 @vscode/markdown-it-katex 渲染（$...$ 行内 / $$...$$ 块级），与编辑器预览能力对齐。
 */
import DOMPurify from 'dompurify'
import katex from 'katex'
import MarkdownIt from 'markdown-it'
import katexPlugin from '@vscode/markdown-it-katex'
import highlightjs from 'markdown-it-highlightjs/core'

import { hljs } from '@/components/ui/code-block/highlighter'

import { siteImageUrl } from './image'

const highlightOptions = { hljs, ignoreIllegals: true }

function createRenderer(allowHtml: boolean) {
  return new MarkdownIt({ html: allowHtml, linkify: true, breaks: false })
    .use(katexPlugin)
    .use(highlightjs, highlightOptions)
}

type MarkdownRenderer = ReturnType<typeof createRenderer>

const SAFE_STYLE_PROPERTIES = new Set([
  'height', 'width', 'min-width', 'max-width',
  'top', 'bottom', 'vertical-align',
  'margin', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
  'padding', 'padding-top', 'padding-right', 'padding-bottom', 'padding-left',
  'font-size', 'line-height', 'letter-spacing', 'white-space',
  'border-width', 'border-top-width', 'border-right-width',
  'border-bottom-width', 'border-left-width',
  'position', 'overflow', 'text-align',
])

/** KaTeX needs inline layout styles; keep only a tightly scoped, safe subset. */
function sanitizeStyleValue(value: string): string {
  const declarations: string[] = []
  for (const declaration of value.split(';')) {
    const colon = declaration.indexOf(':')
    if (colon < 0) continue
    const property = declaration.slice(0, colon).trim().toLowerCase()
    const rawValue = declaration.slice(colon + 1).trim()
    if (!SAFE_STYLE_PROPERTIES.has(property) || !rawValue) continue
    if (/url\s*\(|expression|javascript:|@import|behavior|var\s*\(/i.test(rawValue)) {
      continue
    }
    if (property === 'position') {
      if (rawValue.toLowerCase() !== 'relative') continue
    } else if (property === 'overflow') {
      if (!['hidden', 'visible'].includes(rawValue.toLowerCase())) continue
    } else if (property === 'text-align') {
      if (!['left', 'center', 'right'].includes(rawValue.toLowerCase())) continue
    } else if (property === 'white-space') {
      if (rawValue.toLowerCase() !== 'nowrap') continue
    } else if (property !== 'vertical-align' && !/^[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:em|ex|px|pt|%|rem)?$/i.test(rawValue)) {
      continue
    }
    declarations.push(`${property}: ${rawValue}`)
  }
  return declarations.join('; ')
}

const RAW_TAG_RE = /<[a-zA-Z][^>]*>/g
const RAW_STYLE_ATTR_RE = /\sstyle\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/i

/** Sanitize inline styles inside raw HTML tokens while preserving KaTeX layout. */
function sanitizeRawStyleAttrs(html: string): string {
  return html.replace(RAW_TAG_RE, (tag) => {
    const match = RAW_STYLE_ATTR_RE.exec(tag)
    if (!match) return tag
    const cleaned = sanitizeStyleValue(match[1] ?? match[2] ?? match[3] ?? '')
    const base = tag.replace(RAW_STYLE_ATTR_RE, '')
    if (!cleaned) return base
    const closing = base.endsWith('/>') ? '/>' : '>'
    return `${base.slice(0, -closing.length)} style="${cleaned}">`
  })
}

function sanitizeRawStylePlugin(renderer: MarkdownRenderer): void {
  renderer.core.ruler.push('sanitize_raw_style', (state) => {
    for (const token of state.tokens) {
      if (token.type === 'html_block') {
        token.content = sanitizeRawStyleAttrs(token.content)
      }
      for (const child of token.children ?? []) {
        if (child.type === 'html_inline') {
          child.content = sanitizeRawStyleAttrs(child.content)
        }
      }
    }
    return true
  })
}

/** Extract LaTeX source from a legacy KaTeX mathml text and re-render with current KaTeX. */
function upgradeLegacyKatex(source: string): string {
  if (!source.includes('class="katex"')) return source
  const container = document.createElement('div')
  container.innerHTML = source
  const formulas = Array.from(container.querySelectorAll<HTMLElement>('span.katex'))
  const replaced = new Set<HTMLElement>()
  for (const formula of formulas) {
    const mathml = formula.querySelector('.katex-mathml')
    if (!mathml) continue
    const flat = (mathml.textContent ?? '')
      .replace(/\\u(?:200b|200c|200d|2060|feff)/gi, '')
      .replace(/[\u200b\u200c\u200d\u2060\ufeff]/g, '')
    const operatorIndex = flat.search(/[_^\\]/)
    if (operatorIndex < 0) continue
    const starts = new Set<number>()
    for (let index = 0; index < operatorIndex; index += 1) {
      if (/\s/.test(flat[index]!) && !/\s/.test(flat[index + 1] ?? '')) starts.add(index + 1)
    }
    // Legacy mathml text = flattened glyphs + LaTeX source. Try source starts
    // shortly before the first _/^/\, then verify by re-rendering the candidate.
    for (let index = Math.max(0, operatorIndex - 12); index <= operatorIndex; index += 1) {
      if (/[A-Za-z0-9\\]/.test(flat[index] ?? '')) starts.add(index)
    }
    const display = formula.closest('.katex-display') as HTMLElement | null
    const displayMode = display !== null
    let latex: string | null = operatorIndex === 0 ? flat.trim() : null
    if (!latex) {
      for (const start of Array.from(starts).sort((a, b) => a - b)) {
        const candidate = flat.slice(start).trim()
        const prefix = flat.slice(0, start)
        try {
          const html = katex.renderToString(candidate, { displayMode, throwOnError: true })
          const parsed = new DOMParser().parseFromString(html, 'text/html')
          const renderedMathml = parsed.querySelector('.katex-mathml')
          renderedMathml?.querySelectorAll('annotation').forEach((node) => node.remove())
          const rendered = renderedMathml?.textContent ?? ''
          const normalize = (value: string) =>
            value.replace(/[\s\u200b\u200c\u200d\u2060\ufeff]/g, '')
          if (normalize(rendered) === normalize(prefix)) {
            latex = candidate
            break
          }
        } catch {
          // Not a complete LaTeX suffix; try the next boundary.
        }
      }
    }
    if (!latex) continue
    try {
      const rendered = katex.renderToString(latex, { displayMode, throwOnError: true })
      const target = display ?? formula
      if (replaced.has(target)) continue
      replaced.add(target)
      target.outerHTML = rendered
    } catch {
      // Leave the legacy output for the compatibility CSS fallback.
    }
  }
  return container.innerHTML
}

/**
 * LibreOJ / HUSTOJ FPS descriptions are often pretty-printed HTML with 4-space
 * indentation. CommonMark treats 4-space-indented HTML as a code block, which
 * shows raw tags in the statement. Dedent HTML lines outside <pre> so the
 * fragment is parsed as HTML, while keeping code sample indentation intact.
 */
function normalizeStatementHtmlSource(source: string): string {
  if (!/<(?:div|p|h[1-6]|table|ul|ol|pre|blockquote)\b/i.test(source)) return source
  const lines = source.replace(/\r\n?/g, '\n').split('\n')
  let inPre = false
  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index]!
    if (!inPre && /^[ \t]+</.test(line)) {
      lines[index] = line.replace(/^[ \t]+/, '')
    }
    if (/<pre\b/i.test(line)) inPre = true
    if (/<\/pre>/i.test(line)) inPre = false
  }
  return lines.join('\n')
}

const md = createRenderer(false)
const statementMd = createRenderer(true)
sanitizeRawStylePlugin(statementMd)

interface ImageToken {
  attrGet(name: string): unknown
  attrSet(name: string, value: string): void
}

/** 站内插图走 960 档缩略图，并延迟解码，避免长题面里的图片阻塞首屏渲染 */
function applyImageAttrs(token: ImageToken): void {
  const src = token.attrGet('src')
  if (src) token.attrSet('src', siteImageUrl(String(src), 960))
  token.attrSet('loading', 'lazy')
  token.attrSet('decoding', 'async')
}

function installImageRule(renderer: MarkdownRenderer): void {
  const defaultImage = renderer.renderer.rules.image
    ?? ((tokens, idx, options, env, self) => self.renderToken(tokens, idx, options))
  renderer.renderer.rules.image = (tokens, idx, options, env, self) => {
    applyImageAttrs(tokens[idx])
    return defaultImage(tokens, idx, options, env, self)
  }
}

installImageRule(md)
installImageRule(statementMd)

// Strip dangerous CSS declarations from every inline style; KaTeX layout survives.
DOMPurify.addHook('uponSanitizeAttribute', (_node, data) => {
  if (data.attrName === 'style') {
    const cleaned = sanitizeStyleValue(String(data.attrValue ?? ''))
    if (cleaned) data.attrValue = cleaned
    else data.keepAttr = false
  }
})

const SAFE_ATTR = [
  'href', 'title', 'alt', 'src', 'class', 'style', 'aria-hidden', 'encoding',
  'loading', 'decoding',
]

/** Strict allowlist for statement HTML; MathML tags are KaTeX output only. */
const STATEMENT_TAGS = [
  'a', 'b', 'blockquote', 'br', 'caption', 'code', 'col', 'colgroup',
  'dd', 'del', 'div', 'dl', 'dt', 'em', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
  'hr', 'i', 'img', 'li', 'ol', 'p', 'pre', 's', 'span', 'strong', 'sub',
  'sup', 'table', 'tbody', 'td', 'tfoot', 'th', 'thead', 'tr', 'u', 'ul',
  // KaTeX / MathML output
  'math', 'semantics', 'annotation', 'mrow', 'mi', 'mo', 'mn', 'ms', 'mtext',
  'msup', 'msub', 'msubsup', 'mfrac', 'msqrt', 'mroot', 'mstyle', 'mtable',
  'mtr', 'mtd', 'munder', 'mover', 'munderover', 'mpadded', 'mphantom',
]

const SAFE_URI = /^(?:(?:https?|mailto):|\/(?!\/)|#)/i

function sanitize(html: string, allowHtml: boolean): string {
  if (!allowHtml) {
    return DOMPurify.sanitize(html, {
      ALLOWED_ATTR: SAFE_ATTR,
      FORBID_TAGS: ['style', 'form', 'input', 'iframe', 'script', 'object', 'embed', 'svg'],
    })
  }
  return DOMPurify.sanitize(html, {
    ALLOWED_TAGS: STATEMENT_TAGS,
    ALLOWED_ATTR: SAFE_ATTR,
    ADD_ATTR: ['loading', 'decoding'],
    ALLOWED_URI_REGEXP: SAFE_URI,
    FORBID_TAGS: ['style', 'form', 'input', 'iframe', 'script', 'object', 'embed', 'svg'],
  })
}

export function renderMarkdown(source: string | null | undefined): string {
  if (!source) return ''
  return sanitize(md.render(source), false)
}

/** Trusted statement/editorial renderer: sanitized inline HTML is allowed. */
export function renderStatementMarkdown(source: string | null | undefined): string {
  if (!source) return ''
  return sanitize(statementMd.render(normalizeStatementHtmlSource(upgradeLegacyKatex(source))), true)
}
/**
 * 评论内容渲染：完整 Markdown（与所见即所得编辑器一致），但图片只允许本站上传地址，
 * 外部图床一律退回 alt 文本，避免渲染不可信资源。
 */
const SITE_IMAGE_RE = /^\/api\/v1\/files\/[A-Za-z0-9_./-]+$/

const commentMd = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
}).use(highlightjs, highlightOptions)

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

const defaultImage = commentMd.renderer.rules.image
  ?? ((tokens, idx, options, env, self) => self.renderToken(tokens, idx, options))

commentMd.renderer.rules.image = (tokens, idx, options, env, self) => {
  const token = tokens[idx]
  const src = String(token.attrGet('src') ?? '')
  if (typeof env?.privateImages === 'number') {
    const match = /^attachment:([0-3])$/.exec(src)
    if (!match || Number(match[1]) >= env.privateImages) return escapeHtml(String(token.content))
    // Only the authenticated image component may supply a src, after sanitization.
    return `<img data-attachment="${match[1]}" class="comment-image" alt="🖼️">`
  }
  if (!SITE_IMAGE_RE.test(src))
    return escapeHtml(String(token.content))
  token.attrSet('class', 'comment-image')
  applyImageAttrs(token)
  return defaultImage(tokens, idx, options, env, self)
}

const defaultLinkOpen = commentMd.renderer.rules.link_open
  ?? ((tokens, idx, options, env, self) => self.renderToken(tokens, idx, options))

commentMd.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  tokens[idx].attrSet('target', '_blank')
  tokens[idx].attrSet('rel', 'noopener noreferrer nofollow')
  return defaultLinkOpen(tokens, idx, options, env, self)
}

export function renderCommentMarkdown(source: string | null | undefined, privateImages?: number): string {
  if (!source) return ''
  return DOMPurify.sanitize(commentMd.render(source, {privateImages}), {
    ALLOWED_ATTR: ['href', 'title', 'alt', 'src', 'class', 'target', 'rel', 'loading', 'decoding'],
    FORBID_TAGS: ['style', 'form', 'input', 'iframe', 'script'],
  })
}
