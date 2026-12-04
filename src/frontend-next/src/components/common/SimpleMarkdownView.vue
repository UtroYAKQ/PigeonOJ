<script setup lang="ts">
import { computed } from 'vue'

import { renderMarkdownLite } from '@/utils/markdown-lite'

const props = defineProps<{ source: string | null | undefined }>()
const html = computed(() => renderMarkdownLite(props.source))
</script>

<template>
  <div class="markdown" v-html="html" />
</template>