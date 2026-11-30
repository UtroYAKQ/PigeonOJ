import type { MaybeRefOrGetter } from 'vue'
import type { HighlightedToken } from './highlighter'
import { computed, toValue } from 'vue'

import { highlightCode } from './highlighter'

export function useHighlightedCode(
  value: MaybeRefOrGetter<string>,
  language: MaybeRefOrGetter<string>,
) {
  // highlight.js 同步高亮：直接 computed，无异步加载，因此不会出现「先纯文本后补色」的闪烁
  return computed<HighlightedToken[][]>(() => {
    const raw = toValue(value)
    const code = raw.endsWith('\n') ? raw.slice(0, -1) : raw
    return (
      highlightCode(code, toValue(language))
      ?? code.split('\n').map(line => (line ? [{ content: line }] : []))
    )
  })
}