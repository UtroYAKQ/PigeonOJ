<script setup lang="ts">
/**
 * 用户文本（评论 / 举报理由）的 Markdown 渲染：
 * 站内图片白名单 + 外链 noopener 处理 + DOMPurify 过滤，与评论区展示口径一致。
 */
import { computed } from 'vue'

import { renderCommentMarkdown } from '@/utils/markdown'

const props = defineProps<{ source: string | null | undefined }>()

const html = computed(() => renderCommentMarkdown(props.source))
</script>

<template>
  <div class="comment-body break-words text-[13px] leading-6" v-html="html" />
</template>

<style scoped>
.comment-body :deep(p) {
  margin: 0;
}

.comment-body :deep(p + p) {
  margin-top: 4px;
}

.comment-body :deep(.comment-image) {
  max-width: 100%;
  max-height: 240px;
  margin: 4px 0;
  border: 1px solid var(--border);
  border-radius: 4px;
  object-fit: contain;
}

.comment-body :deep(a) {
  text-decoration: underline;
  text-underline-offset: 2px;
}

.comment-body :deep(ul),
.comment-body :deep(ol) {
  margin: 4px 0;
  padding-left: 1.25rem;
}

.comment-body :deep(ul) {
  list-style: disc;
}

.comment-body :deep(ol) {
  list-style: decimal;
}

.comment-body :deep(blockquote) {
  margin: 4px 0;
  border-left: 2px solid var(--border);
  padding-left: 8px;
  color: var(--muted-foreground);
}

.comment-body :deep(pre) {
  margin: 4px 0;
  overflow-x: auto;
  border-radius: 4px;
  background: var(--muted);
  padding: 8px;
  font-size: 12px;
}

.comment-body :deep(code) {
  border-radius: 3px;
  background: var(--muted);
  padding: 0 2px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
</style>