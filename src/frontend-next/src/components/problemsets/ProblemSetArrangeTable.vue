<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ChevronUp, GripVertical, Trash2 } from '@lucide/vue'

import IconActionButton from '@/components/common/IconActionButton.vue'
import LineList from '@/components/common/LineList.vue'
import type { ProblemSetItem } from '@/types'

const props = withDefaults(
  defineProps<{
    items: ProblemSetItem[]
    total?: number
    page?: number
    pageSize?: number
    offset?: number
    loading?: boolean
    disabled?: boolean
    emptyText?: string
    /** 标题可点击查看题目（只读预览入口） */
    previewable?: boolean
  }>(),
  { total: 0, page: 1, pageSize: 20, offset: 0, loading: false, disabled: false, emptyText: '', previewable: false },
)

const emit = defineEmits<{
  move: [index: number, delta: number]
  remove: [item: ProblemSetItem]
  reorder: [from: number, to: number]
  preview: [item: ProblemSetItem]
  'update:page': [page: number]
  'update:pageSize': [pageSize: number]
}>()

const { t } = useI18n()

/** 原生 HTML5 拖拽（零依赖）：拖起行半透明，目标行顶部插入线指示落点 */
const dragIndex = ref<number | null>(null)
const overIndex = ref<number | null>(null)

function resetDrag(): void {
  dragIndex.value = null
  overIndex.value = null
}

function onDragStart(index: number, event: Event): void {
  if (props.disabled) return
  const dragEvent = event as DragEvent
  dragIndex.value = index
  if (dragEvent.dataTransfer) {
    // dataTransfer 必须写入数据，否则 Firefox 不触发 dragover / drop
    dragEvent.dataTransfer.effectAllowed = 'move'
    dragEvent.dataTransfer.setData('text/plain', String(index))
  }
}

function onDragOver(index: number, event: Event): void {
  if (props.disabled || dragIndex.value === null) return
  event.preventDefault()
  const dragEvent = event as DragEvent
  if (dragEvent.dataTransfer) dragEvent.dataTransfer.dropEffect = 'move'
  if (overIndex.value !== index) overIndex.value = index
}

function onDrop(index: number): void {
  if (props.disabled || dragIndex.value === null) {
    resetDrag()
    return
  }
  const from = dragIndex.value
  resetDrag()
  if (from !== index) emit('reorder', from, index)
}

watch(
  () => props.disabled,
  (disabled) => {
    if (disabled) resetDrag()
  },
)

function limits(item: ProblemSetItem): string {
  return `${item.time_limit_ms ?? '--'} ms / ${item.memory_limit_mb ?? '--'} MB`
}

function difficulty(item: ProblemSetItem): string {
  return (item.difficulty ?? null) === null ? '--' : String(item.difficulty)
}
</script>

<template>
  <LineList
    :items="items"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :show-pager="true"
    :loading="loading"
    :get-key="(item: ProblemSetItem) => item.problem_id"
    :empty-text="emptyText || t('problemSets.detail.empty')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
  >
    <template #header>
      <div
        class="grid min-h-10 items-center gap-3 px-3 py-2 text-xs font-medium text-muted-foreground"
        style="grid-template-columns: 60px minmax(0, 1fr) 80px 150px 124px"
      >
        <span>{{ t('problemSets.detail.orderLabel') }}</span>
        <span>{{ t('problemSets.list.titleLabel') }}</span>
        <span>{{ t('problemSets.detail.difficulty') }}</span>
        <span>{{ t('problems.list.limits') }}</span>
        <span />
      </div>
    </template>

    <template #item="{ item, index }">
      <div
        class="grid w-full items-center gap-3 px-3 py-2.5"
        style="grid-template-columns: 60px minmax(0, 1fr) 80px 150px 124px"
        :draggable="!disabled"
        :class="[
          !disabled ? 'cursor-grab' : '',
          dragIndex === index ? 'opacity-40' : '',
          overIndex === index && dragIndex !== null
            ? 'shadow-[inset_0_2px_0_0_var(--primary)]'
            : '',
        ]"
        @dragstart="onDragStart(index, $event)"
        @dragover="onDragOver(index, $event)"
        @drop.prevent="onDrop(index)"
        @dragend="resetDrag"
      >
        <span class="inline-flex items-center gap-1 text-[12px] tabular-nums text-muted-foreground">
          <GripVertical class="size-3.5 text-muted-foreground/60" aria-hidden="true" />
          {{ offset + index + 1 }}
        </span>
        <button
          v-if="previewable"
          type="button"
          class="min-w-0 truncate text-left text-[13px] font-medium text-foreground transition-colors hover:text-primary hover:underline"
          @click.stop="emit('preview', item)"
        >
          {{ item.title }}
        </button>
        <span v-else class="min-w-0 truncate text-[13px] font-medium">{{ item.title }}</span>
        <span class="text-[12.5px] tabular-nums text-muted-foreground">{{ difficulty(item) }}</span>
        <span class="text-[12.5px] tabular-nums text-muted-foreground">{{ limits(item) }}</span>
        <span class="flex items-center justify-end gap-0.5">
          <IconActionButton
            :icon="ChevronUp"
            :label="t('action.moveUp')"
            :disabled="disabled || offset + index === 0"
            @click="emit('move', index, -1)"
          />
          <IconActionButton
            :icon="ChevronDown"
            :label="t('action.moveDown')"
            :disabled="disabled || offset + index === total - 1"
            @click="emit('move', index, 1)"
          />
          <IconActionButton
            :icon="Trash2"
            :label="t('problemSets.detail.remove')"
            tone="danger"
            :disabled="disabled"
            @click="emit('remove', item)"
          />
        </span>
      </div>
    </template>
  </LineList>
</template>
