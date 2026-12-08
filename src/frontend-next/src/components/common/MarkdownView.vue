<script setup lang="ts">
import { computed } from 'vue'

import { renderMarkdown, renderStatementMarkdown } from '@/utils/markdown'
import 'katex/dist/katex.min.css'

const props = defineProps<{
  source: string | null | undefined
  wrapCode?: boolean
  /** 题面等受管内容开启；社区用户内容保持 false */
  enableHtml?: boolean
}>()
const html = computed(() =>
  props.enableHtml ? renderStatementMarkdown(props.source) : renderMarkdown(props.source),
)
</script>

<template>
  <div class="markdown" :class="{ 'markdown-wrap-code': wrapCode }" v-html="html" />
</template>
