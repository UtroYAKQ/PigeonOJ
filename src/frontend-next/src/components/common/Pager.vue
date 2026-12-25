<script setup lang="ts">
import { computed, ref } from 'vue'
import { ChevronLeft, ChevronRight } from '@lucide/vue'
import { useElementSize, useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import {
  Pagination,
  PaginationContent,
  PaginationEllipsis,
  PaginationItem,
  PaginationNext,
  PaginationPrevious,
} from '@/components/ui/pagination'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

const props = withDefaults(
  defineProps<{
    page: number
    pageSize: number
    total: number
    pageSizes?: number[]
    showSizePicker?: boolean
    fitContainer?: boolean
  }>(),
  { pageSizes: () => [20, 50, 100], showSizePicker: false, fitContainer: false },
)

const emit = defineEmits<{
  'update:page': [value: number]
  'update:pageSize': [value: number]
}>()

const { t } = useI18n()
// 分栏列表可能远窄于视口；第一个布局帧也使用紧凑模式，避免分页器撑开滚动区。
const root = ref<HTMLElement | null>(null)
const { width } = useElementSize(() => props.fitContainer ? root.value : null)
const viewportNarrow = useMediaQuery('(max-width: 640px)')
const isNarrow = computed(() => props.fitContainer ? width.value <= 640 : viewportNarrow.value)

const sizeValue = computed({
  get: () => String(props.pageSize),
  set: (value: string) => {
    emit('update:pageSize', Number(value))
  },
})

const pageValue = computed({
  get: () => props.page,
  set: (value: number) => {
    if (value !== props.page) emit('update:page', value)
  },
})
</script>

<template>
  <div
    ref="root"
    class="flex items-center justify-between gap-2"
    :class="fitContainer ? 'min-w-0 flex-wrap' : 'sm:gap-3'"
  >
    <div
      class="items-center gap-2 text-xs text-muted-foreground"
      :class="fitContainer ? (width >= 400 ? 'flex' : 'hidden') : 'hidden min-[400px]:flex'"
    >
      <slot name="left">
        <span class="tabular-nums">{{ t('app.totalItems', { count: total }) }}</span>
      </slot>
    </div>

    <div
      class="ml-auto flex min-w-0 items-center gap-2"
      :class="fitContainer ? 'max-w-full flex-wrap justify-end' : 'flex-nowrap sm:gap-3'"
    >
      <div
        v-if="showSizePicker"
        class="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"
      >
        <span :class="fitContainer ? { hidden: width < 400 } : 'hidden min-[400px]:inline'">
          {{ t('app.perPage') }}
        </span>
        <Select v-model="sizeValue">
          <SelectTrigger size="sm" class="h-8 w-[74px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="size in pageSizes" :key="size" :value="String(size)">
              {{ size }}
            </SelectItem>
          </SelectContent>
        </Select>
      </div>

      <Pagination
        v-model:page="pageValue"
        :total="total"
        :items-per-page="pageSize"
        :sibling-count="isNarrow ? 0 : 1"
        :show-edges="!isNarrow"
        class="w-auto shrink-0 justify-end"
      >
        <PaginationContent v-slot="{ items }">
          <PaginationPrevious :aria-label="t('action.prevPage')">
            <ChevronLeft class="size-4" />
          </PaginationPrevious>
          <template v-for="(item, index) in items" :key="`${item.type}-${index}`">
            <PaginationEllipsis v-if="item.type === 'ellipsis'" />
            <PaginationItem v-else :value="item.value" :is-active="item.value === page">
              {{ item.value }}
            </PaginationItem>
          </template>
          <PaginationNext :aria-label="t('action.nextPage')">
            <ChevronRight class="size-4" />
          </PaginationNext>
        </PaginationContent>
      </Pagination>
    </div>
  </div>
</template>
