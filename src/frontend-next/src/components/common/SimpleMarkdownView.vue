<script setup lang="ts">
import { ref, watch } from 'vue'

const props = defineProps<{ source: string | null | undefined }>()

const html = ref('')

type Renderer = (source: string | null | undefined) => string
let rendererPromise: Promise<Renderer> | undefined

/** 首页公告等纯文本场景：markdown-it 首次渲染时按需加载，不阻塞首屏 */
function getRenderer(): Promise<Renderer> {
  rendererPromise ??= (async () => {
    const mod = await import('@/utils/markdown-lite')
    return mod.renderMarkdownLite
  })()
  return rendererPromise
}

let renderToken = 0
watch(
  () => props.source,
  async (source) => {
    const token = ++renderToken
    if (!source) {
      html.value = ''
      return
    }
    const render = await getRenderer()
    if (token === renderToken) html.value = render(source)
  },
  { immediate: true },
)
</script>

<template>
  <div class="markdown" v-html="html" />
</template>