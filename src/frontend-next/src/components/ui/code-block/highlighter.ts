// 展示侧语法高亮：highlight.js（同步、轻量，无异步后补闪烁）。
// 输出仍按「行 → token 数组」组织，供 CodeBlockView / MarkdownView 复用。
import hljs from 'highlight.js/lib/core'
import bash from 'highlight.js/lib/languages/bash'
import cpp from 'highlight.js/lib/languages/cpp'
import css from 'highlight.js/lib/languages/css'
import diff from 'highlight.js/lib/languages/diff'
import java from 'highlight.js/lib/languages/java'
import javascript from 'highlight.js/lib/languages/javascript'
import json from 'highlight.js/lib/languages/json'
import markdown from 'highlight.js/lib/languages/markdown'
import php from 'highlight.js/lib/languages/php'
import python from 'highlight.js/lib/languages/python'
import sql from 'highlight.js/lib/languages/sql'
import typescript from 'highlight.js/lib/languages/typescript'
import xml from 'highlight.js/lib/languages/xml'
import yaml from 'highlight.js/lib/languages/yaml'

hljs.registerLanguage('bash', bash)
hljs.registerLanguage('cpp', cpp)
hljs.registerLanguage('css', css)
hljs.registerLanguage('diff', diff)
hljs.registerLanguage('java', java)
hljs.registerLanguage('javascript', javascript)
hljs.registerLanguage('json', json)
hljs.registerLanguage('markdown', markdown)
hljs.registerLanguage('php', php)
hljs.registerLanguage('python', python)
hljs.registerLanguage('sql', sql)
hljs.registerLanguage('typescript', typescript)
hljs.registerLanguage('xml', xml)
hljs.registerLanguage('yaml', yaml)

export interface HighlightedToken {
  content: string
  /** highlight.js 的 token 类名，如 hljs-keyword；普通文本为空 */
  className?: string
}

const aliases: Record<string, string> = {
  'c++': 'cpp',
  cpp17: 'cpp',
  cxx: 'cpp',
  java21: 'java',
  sqlite: 'sql',
  'php8.3': 'php',
  js: 'javascript',
  md: 'markdown',
  py: 'python',
  'python3.12': 'python',
  python3: 'python',
  py3: 'python',
  sh: 'bash',
  shell: 'bash',
  shellscript: 'bash',
  ts: 'typescript',
  yml: 'yaml',
  zsh: 'bash',
  html: 'xml',
  vue: 'xml',
}

for (const [alias, canonical] of Object.entries(aliases)) {
  if (!hljs.getLanguage(alias))
    hljs.registerAliases([alias], { languageName: canonical })
}

function resolveLanguage(language: string): string | null {
  const name = language.toLowerCase()
  if (name === 'ansi' || name === 'text' || name === 'plaintext')
    return 'plaintext'
  if (hljs.getLanguage(name))
    return name
  const alias = aliases[name]
  if (alias && hljs.getLanguage(alias))
    return alias
  return null
}

/** 把 hljs 返回的 HTML 按换行拆成「行 → token」，保留每个 token 的类名 */
function htmlToLines(html: string): HighlightedToken[][] {
  if (typeof document === 'undefined')
    return html.split('\n').map(line => (line ? [{ content: line }] : []))

  const lines: HighlightedToken[][] = [[]]
  const push = (text: string, className?: string): void => {
    const parts = text.split('\n')
    for (let i = 0; i < parts.length; i++) {
      if (i > 0) lines.push([])
      const piece = parts[i] ?? ''
      if (piece) lines[lines.length - 1]!.push({ content: piece, className })
    }
  }

  const container = document.createElement('div')
  container.innerHTML = html
  const walk = (node: Node, className?: string): void => {
    if (node.nodeType === 3) {
      push(node.textContent ?? '', className)
      return
    }
    if (node.nodeType !== 1) return
    const el = node as HTMLElement
    const next = el.className && el.className.trim() ? el.className : className
    el.childNodes.forEach(child => walk(child, next))
  }
  container.childNodes.forEach(node => walk(node))
  return lines
}

/** 同步高亮，返回按行组织的 token；未知语言返回 null。 */
export function highlightCode(code: string, language: string): HighlightedToken[][] | null {
  const lang = resolveLanguage(language)
  if (!lang)
    return null
  if (lang === 'plaintext')
    return code.split('\n').map(line => (line ? [{ content: line }] : []))
  const html = hljs.highlight(code, { language: lang, ignoreIllegals: true }).value
  return htmlToLines(html)
}

/** 兼容旧调用方：highlight.js 同步注册，无需预热。 */
export function preloadCodeHighlighting(_languages: readonly string[] = []): void {}
export { hljs }