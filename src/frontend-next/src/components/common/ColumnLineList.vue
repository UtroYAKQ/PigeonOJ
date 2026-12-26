<script setup lang="ts">
import { computed, provide, toDisplayString } from 'vue'
import { useI18n } from 'vue-i18n'

import EmptyState from '@/components/common/EmptyState.vue'
import { wrapTableText } from '@/components/common/table-text'
import Pager from '@/components/common/Pager.vue'
import VNodeContent from '@/components/common/VNodeContent'
import { tableLayout } from '@/components/common/table-layout'
import type { AppTableColumn } from '@/components/common/table-types'
import { Checkbox } from '@/components/ui/checkbox'
import { Skeleton } from '@/components/ui/skeleton'
import { TooltipHint } from '@/components/ui/tooltip'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

/**
 * 列驱动的数据表格：由 AppTableColumn 生成 shadcn Table 的表头与单元格。
 * 不分页的列表直接使用；分页列表用 PaginatedTable（本组件 + 分页开关）。
 */
const props = withDefaults(
  defineProps<{
    columns: AppTableColumn<any>[]
    items: any[]
    loading?: boolean
    total?: number
    page?: number
    pageSize?: number
    pageSizes?: number[]
    showSizePicker?: boolean
    showPager?: boolean
    emptyText?: string
    skeletonCount?: number
    rowClick?: (row: any) => void
    /** 题目入口：title 列使用真实链接，在新标签页打开，整行保留相同操作。 */
    rowHref?: (row: any) => string | undefined
    rowDisabled?: (row: any) => boolean
    /** 行悬停 / 聚焦：预取详情页资源等轻量动作，不改变点击语义 */
    rowHover?: (row: any) => void
    rowClass?: (row: any) => string
    selectable?: boolean
    rowKey?: (row: any) => string | number
    selectedKeys?: Array<string | number>
    minWidth?: string
  }>(),
  { selectedKeys: () => [] },
)

type ColumnLineListEmits = {
  'update:page': [value: number]
  'update:pageSize': [value: number]
  'update:selectedKeys': [value: Array<string | number>]
}

const emit = defineEmits<ColumnLineListEmits>()

const { t } = useI18n()
provide(wrapTableText, true)

const layout = computed(() => tableLayout(props.columns, props.selectable, props.minWidth))

const selectedSet = computed(() => new Set(props.selectedKeys))

function keyOf(row: any, index: number): string | number {
  return props.rowKey ? props.rowKey(row) : index
}

const pageKeys = computed(() => props.items.map((row, index) => keyOf(row, index)))
const selectedOnPage = computed(() => pageKeys.value.filter((key) => selectedSet.value.has(key)))
const allSelected = computed(
  () => pageKeys.value.length > 0 && selectedOnPage.value.length === pageKeys.value.length,
)
const someSelected = computed(
  () => selectedOnPage.value.length > 0 && selectedOnPage.value.length < pageKeys.value.length,
)

function toggleAll(checked: boolean): void {
  const next = new Set(props.selectedKeys)
  for (const key of pageKeys.value) {
    if (checked) next.add(key)
    else next.delete(key)
  }
  emit('update:selectedKeys', [...next])
}

function toggleRow(row: any, index: number): void {
  const key = keyOf(row, index)
  const next = new Set(props.selectedKeys)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  emit('update:selectedKeys', [...next])
}

function onToggleAll(value: boolean | 'indeterminate'): void {
  toggleAll(value === true)
}

function hrefOf(row: any): string | undefined {
  return props.rowDisabled?.(row) ? undefined : props.rowHref?.(row)
}

function canOpen(row: any): boolean {
  return !props.rowDisabled?.(row) && (!!props.rowClick || !!hrefOf(row))
}

function activateRow(event: MouseEvent | KeyboardEvent, row: any): void {
  if (hrefOf(row)) {
    // Reuse the row's real anchor during the user's gesture, rather than
    // router navigation or an asynchronous popup. Its click won't bubble.
    const element = event.currentTarget as HTMLElement
    element.querySelector<HTMLAnchorElement>('a[data-row-link]')?.click()
  } else {
    props.rowClick?.(row)
  }
}

function onRowClick(event: MouseEvent, row: any): void {
  if (!canOpen(row)) return
  if (hrefOf(row) && event.defaultPrevented) return
  if (hrefOf(row) && event.target instanceof Element) {
    const control = event.target.closest('a,button,input,select,textarea,[role="button"],[role="link"],[contenteditable="true"]')
    if (control && control !== event.currentTarget) return
  }
  activateRow(event, row)
}

function onRowKeydown(event: KeyboardEvent, row: any): void {
  if (!canOpen(row) || event.target !== event.currentTarget) return
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  activateRow(event, row)
}

function renderCell(column: AppTableColumn<any>, row: any, index: number) {
  const value = column.cell ? column.cell(row, index) : row[column.key]
  if (value == null) return null
  if (!column.cell || typeof value === 'string' || typeof value === 'number') {
    return toDisplayString(value)
  }
  return value
}

// Fixed metadata tracks reserve room for translated labels rather than gutters.
function gutterClass(column: AppTableColumn<any>): string {
  return column.width && /^\d+px$/.test(column.width) && parseFloat(column.width) <= 112
    ? 'px-2'
    : 'px-3'
}

function alignClass(column: AppTableColumn<any>): string {
  if (column.align === 'right') return 'text-right'
  if (column.align === 'center') return 'text-center'
  return 'text-left'
}

</script>

<template>
  <div class="flex min-h-[320px] min-w-0 flex-1 flex-col">
    <div
      class="list-column-table flex min-h-0 flex-1 flex-col overflow-auto max-sm:[scrollbar-width:none] max-sm:[&::-webkit-scrollbar]:hidden [&_[data-slot=table-container]]:overflow-visible"
    >
      <Table
        class="table-fixed"
        :style="{ minWidth: layout.minWidth, maxWidth: layout.maxWidth, containerType: 'inline-size' }"
      >
        <colgroup>
          <col v-if="selectable" :style="{ width: layout.selectWidth }" />
          <col v-for="(column, i) in columns" :key="column.key" :style="{ width: layout.widths[i] }" />
        </colgroup>

        <TableHeader class="sticky top-0 z-10 bg-surface">
          <TableRow class="hover:bg-transparent">
            <TableHead v-if="selectable" class="w-10">
              <Checkbox
                :aria-label="t('action.selectAll')"
                :model-value="someSelected ? 'indeterminate' : allSelected"
                @update:model-value="onToggleAll"
              />
            </TableHead>
            <TableHead
              v-for="column in columns"
              :key="column.key"
              :class="[gutterClass(column), column.headerClass, alignClass(column), 'py-1.5 text-xs leading-tight whitespace-normal [overflow-wrap:anywhere]']"
            >
              <TooltipHint v-if="column.headerHint" :text="column.headerHint">
                <span tabindex="0" class="cursor-help rounded-sm focus-visible:ring-2 focus-visible:ring-ring">{{ column.title }}</span>
              </TooltipHint>
              <template v-else>{{ column.title }}</template>
            </TableHead>
          </TableRow>
        </TableHeader>

        <TableBody>
          <template v-if="loading">
            <TableRow
              v-for="index in skeletonCount ?? 6"
              :key="`skeleton-${index}`"
              class="hover:bg-transparent"
            >
              <TableCell v-if="selectable">
                <Skeleton class="size-3.5" />
              </TableCell>
              <TableCell v-for="column in columns" :key="column.key" class="px-3 py-3">
                <Skeleton class="h-3.5 w-full max-w-[160px]" />
              </TableCell>
            </TableRow>
          </template>

          <template v-else-if="items.length">
            <TableRow
              v-for="(item, index) in items"
              :key="keyOf(item, index)"
              :class="[canOpen(item) ? 'cursor-pointer' : '', rowClass?.(item)]"
              :role="hrefOf(item) ? 'link' : canOpen(item) ? 'button' : undefined"
              :tabindex="canOpen(item) ? 0 : undefined"
              @click="onRowClick($event, item)"
              @mouseenter="rowHover?.(item)"
              @focus="rowHover?.(item)"
              @keydown="onRowKeydown($event, item)"
            >
              <TableCell v-if="selectable" class="w-10" @click.stop>
                <Checkbox
                  :aria-label="t('action.selectRow')"
                  :model-value="selectedSet.has(keyOf(item, index))"
                  @update:model-value="toggleRow(item, index)"
                />
              </TableCell>
              <TableCell
                v-for="column in columns"
                :key="column.key"
                :class="[
                  'whitespace-normal [overflow-wrap:anywhere] text-[13.5px] py-3',
                  gutterClass(column),
                  column.cellClass,
                  alignClass(column),
                ]"
              >
                <a
                  v-if="column.key === 'title' && hrefOf(item)"
                  :href="hrefOf(item)"
                  target="_blank"
                  rel="noopener"
                  data-row-link
                  class="no-underline"
                  @click.stop
                  @auxclick.stop
                  @focus="rowHover?.(item)"
                >
                  <VNodeContent :node="renderCell(column, item, index)" />
                </a>
                <VNodeContent v-else :node="renderCell(column, item, index)" />
              </TableCell>
            </TableRow>
          </template>

          </TableBody>
      </Table>

      <div
        v-if="!loading && !items.length"
        class="list-empty"
      >
        <slot name="empty">
          <EmptyState :text="emptyText ?? t('common.noData')" />
        </slot>
      </div>
    </div>

    <div v-if="showPager" class="shrink-0 border-t border-border pt-3">
      <Pager
        :page="page ?? 1"
        :page-size="pageSize ?? items.length"
        :total="total ?? items.length"
        :page-sizes="pageSizes"
        :show-size-picker="showSizePicker"
        @update:page="emit('update:page', $event)"
        @update:page-size="emit('update:pageSize', $event)"
      >
        <template #left>
          <slot name="pager-left">
            <span class="tabular-nums">{{ t('app.totalItems', { count: total ?? items.length }) }}</span>
          </slot>
        </template>
      </Pager>
    </div>
  </div>
</template>

<style scoped>
/* A translated status or long custom tag is table data too. Let its capsule
   gain a line rather than painting across the next cell. */
.list-column-table :deep(td [data-slot='badge']) {
  min-width: 0;
  max-width: 100%;
  height: auto;
  min-height: 1.25rem;
  flex-shrink: 1;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.2;
  text-align: left;
}
</style>
