<script setup lang="ts">
/**
 * 图标操作按钮（列表行内操作用）：统一 Tooltip 提示 + 图标按钮样式。
 * 悬停提示必须走项目 Tooltip（TooltipHint），禁止用原生 title（样式不可控、与主题不一致）。
 */
import { computed } from 'vue'
import type { Component } from 'vue'

import { Button } from '@/components/ui/button'
import { TooltipHint } from '@/components/ui/tooltip'

const props = withDefaults(
  defineProps<{
    /** 图标组件（lucide） */
    icon: Component
    /** 悬停提示 / 无障碍名称 */
    label: string
    /** 语义色：普通 / 危险 / 正向 */
    tone?: 'default' | 'danger' | 'positive'
    disabled?: boolean
  }>(),
  { tone: 'default', disabled: false },
)

const emit = defineEmits<{ click: [event: MouseEvent] }>()

const toneClass = computed(() =>
  props.tone === 'danger'
    ? 'hover:bg-destructive/10 hover:text-destructive'
    : props.tone === 'positive'
      ? 'text-emerald-600 hover:text-emerald-600 dark:text-emerald-400'
      : '',
)

function onClick(event: MouseEvent): void {
  event.stopPropagation()
  emit('click', event)
}
</script>

<template>
  <TooltipHint :text="label">
    <Button
      variant="ghost"
      size="icon-xs"
      :class="toneClass"
      :aria-label="label"
      :disabled="disabled"
      @click="onClick"
    >
      <component :is="icon" class="size-3.5" />
    </Button>
  </TooltipHint>
</template>