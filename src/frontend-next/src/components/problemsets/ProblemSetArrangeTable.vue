<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { useRowReorder } from '@/composables/useRowReorder'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ChevronUp, GripVertical, Trash2 } from '@lucide/vue'

import IconActionButton from '@/components/common/IconActionButton.vue'
import LineList from '@/components/common/LineList.vue'
import Pager from '@/components/common/Pager.vue'
import type { ProblemSetItem } from '@/types'

const props = withDefaults(
  defineProps<{
    items: ProblemSetItem[]
    total?: number
    page?: number
    offset?: number
    loading?: boolean
    disabled?: boolean
    emptyText?: string
    /** 标题可点击查看题目（只读预览入口）：按题目判断，新增草稿不提供预览 */
    previewable?: (item: ProblemSetItem) => boolean
  }>(),
  {
    total: 0,
    page: 1,
    offset: 0,
    loading: false,
    disabled: false,
    emptyText: '',
    previewable: undefined,
  },
)

const emit = defineEmits<{
  move: [index: number, delta: number]
  remove: [item: ProblemSetItem]
  reorder: [from: number, to: number]
  preview: [item: ProblemSetItem]
  'update:page': [page: number]
}>()

const { t } = useI18n()

/** 题目列表固定每页 20 题 */
const PAGE_SIZE = 20

// 表头与题目行共用列定义，LineList 的最小宽度为标题保留空间。
const gridColumns = { gridTemplateColumns: '56px minmax(0, 1fr) 72px 136px 104px' }

const { dragIndex, overIndex, resetDrag, onDragStart, onDragOver, onDrop } = useRowReorder(
  () => props.disabled,
  (from, to) => emit('reorder', from, to),
)

function limits(item: ProblemSetItem): string {
  return `${item.time_limit_ms ?? '--'} ms / ${item.memory_limit_mb ?? '--'} MB`
}

function difficulty(item: ProblemSetItem): string {
  return (item.difficulty ?? null) === null ? '--' : String(item.difficulty)
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <LineList
      :items="items"
      :total="total"
      :page="page"
      :page-size="PAGE_SIZE"
      :show-pager="false"
      min-width="640px"
      :loading="loading"
      :get-key="(item: ProblemSetItem) => item.problem_id"
      :empty-text="emptyText || t('problemSets.detail.empty')"
      class="min-h-0 flex-1"
    >
      <template #header>
        <div
          class="grid min-h-10 items-center gap-3 px-4 py-2 text-xs font-medium text-muted-foreground"
          :style="gridColumns"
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
          class="grid w-full items-center gap-3 px-4 py-2.5"
          :style="gridColumns"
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
          <span
            class="inline-flex items-center gap-1 text-[12px] tabular-nums text-muted-foreground"
          >
            <GripVertical class="size-3.5 text-muted-foreground/60" aria-hidden="true" />
            {{ offset + index + 1 }}
          </span>
          <button
            v-if="previewable?.(item)"
            type="button"
            class="min-w-0 truncate text-left text-[13px] font-medium text-foreground transition-colors hover:text-primary"
            @click.stop="emit('preview', item)"
          >
            <OverflowText :text="item.title" :focusable="false" />
          </button>
          <OverflowText v-else class="min-w-0 truncate text-[13px] font-medium" :text="item.title" />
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

    <div v-if="total > 0" class="shrink-0 border-t border-border/70 px-4 py-2">
<Pager
        :page="page"
        :page-size="PAGE_SIZE"
        :total="total"
        @update:page="emit('update:page', $event)"
      >
        <template #left>
          <span class="tabular-nums">{{ t('app.totalItems', { count: total }) }}</span>
        </template>
      </Pager>
    </div>
  </div>
</template>