<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'

import { renderMarkdown } from '@/utils/markdown'
import 'katex/dist/katex.min.css'
import { highlightCode } from '@/components/ui/code-block/highlighter'

const props = defineProps<{ source: string | null | undefined; wrapCode?: boolean }>()
const html = computed(() => renderMarkdown(props.source))
const root = ref<HTMLElement>()

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

/** v-html 渲染后用 highlight.js 同步给 fenced code 上色（无异步后补闪烁） */
function highlightBlocks(): void {
  const element = root.value
  if (!element) return
  const blocks = Array.from(element.querySelectorAll<HTMLElement>('pre > code'))
  for (const block of blocks) {
    if (block.dataset.highlighted === 'true') continue
    const languageClass = Array.from(block.classList).find((name) =>
      name.startsWith('language-'),
    )
    if (!languageClass) continue
    const language = languageClass.slice('language-'.length).toLowerCase()
    const source = block.textContent ?? ''
    if (!source.trim()) continue
    const lines = highlightCode(source, language)
    if (!lines) continue
    block.innerHTML = lines
      .map((line) =>
        line.length === 0
          ? '\n'
          : line
              .map(
                (token) =>
                  `<span${token.className ? ` class="${token.className}"` : ''}>${escapeHtml(token.content)}</span>`,
              )
              .join(''),
      )
      .join('\n')
    block.dataset.highlighted = 'true'
  }
}

watch(
  html,
  async () => {
    await nextTick()
    highlightBlocks()
  },
  { immediate: true },
)

onMounted(() => {
  highlightBlocks()
})
</script>

<template>
  <div ref="root" class="markdown" :class="{ 'markdown-wrap-code': wrapCode }" v-html="html" />
</template>