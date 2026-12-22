<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { adminListSolutions, adminSetSolutionStatus } from '@/api/community'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import RowActions from '@/components/teams/RowActions.vue'
import type { RowAction } from '@/components/teams/types'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { AdminSolution, SolutionStatus } from '@/types'

const router = useRouter()
const { t } = useI18n()

const items = ref<AdminSolution[]>([])
const loading = ref(false)
const keyword = ref('')
const status = ref<'all' | SolutionStatus>('all')
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await adminListSolutions({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
      status: status.value === 'all' ? undefined : status.value,
    })
    if (!isCurrent(seq)) return
    items.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

const { sync } = useListQuery(
  [
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
    { key: 'status', ref: status, type: 'string', defaultValue: 'all' },
  ],
  { onChange: () => void load() },
)

function onSearch(): void {
  resetPage()
  sync()
  void load()
}

function onPageChange(value: number): void {
  changePage(value)
  sync()
  void load()
}

function onPageSizeChange(value: number): void {
  changeSize(value)
  sync()
  void load()
}

function openDetail(row: AdminSolution): void {
  void router.push(`/admin/solutions/${row.id}`)
}

async function setStatus(row: AdminSolution, next: 'published' | 'removed'): Promise<void> {
  if (next === 'removed') {
    const ok = await confirmDialog({
      title: t('admin.solutions.removeTitle'),
      content: t('admin.solutions.removeConfirm', { title: row.title }),
      positiveText: t('admin.solutions.remove'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok) return
  }
  try {
    await adminSetSolutionStatus(row.id, next)
    message.success(t('common.success'))
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  }
}

function actionsFor(row: AdminSolution): RowAction[] {
  return [
    { key: 'detail', label: t('action.view') },
    row.status === 'published'
      ? { key: 'remove', label: t('admin.solutions.remove'), destructive: true }
      : { key: 'restore', label: t('admin.solutions.restore') },
  ]
}

function onAction(key: string, row: AdminSolution): void {
  if (key === 'detail') {
    openDetail(row)
    return
  }
  void setStatus(row, key === 'remove' ? 'removed' : 'published')
}

const columns = computed<AppTableColumn<AdminSolution>[]>(() => [
  {
    key: 'title',
    minWidth: 252,
    title: t('admin.solutions.title'),
    cell: (row) => h(OverflowText, { text: row.title, class: 'font-medium' }),
  },
  {
    key: 'problem',
    minWidth: 184,
    title: t('admin.solutions.problem'),
    cell: (row) => row.problem.title,
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'author',
    minWidth: 124,
    title: t('admin.solutions.author'),
    cell: (row) => h(UserProfileLink, { userId: row.author.id, nickname: row.author.nickname }),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'comment_count',
    minWidth: 98,
    maxWidth: 138,
    title: t('admin.solutions.commentCount'),
    cell: (row) => String(row.comment_count),
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'status',
    title: t('admin.solutions.status'),
    minWidth: 110,
    maxWidth: 146,
    cell: (row) =>
      h(ToneBadge, {
        tone: row.status === 'published' ? 'success' : 'default',
        label:
          row.status === 'published'
            ? t('problems.solutions.status.published')
            : t('problems.solutions.status.removed'),
      }),
  },
  {
    key: 'updated_at',
    minWidth: 152,
    maxWidth: 189,
    title: t('admin.solutions.updatedAt'),
    cell: (row) => formatDateTime(row.updated_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'ops',
    width: '56px',
    align: 'right',
    cellClass: 'overflow-visible text-clip px-1',
    cell: (row) =>
      h(RowActions, {
        actions: actionsFor(row),
        label: t('action.more'),
        onSelect: (key: string) => onAction(key, row),
      }),
  },
])

onMounted(load)
</script>

<template>
  <WorkbenchShell :title="t('nav.solutionsManage')">
    <template #toolbar>
      <SearchFilterBar
        :keyword="keyword"
        :placeholder="t('admin.solutions.search')"
        @update:keyword="keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <Select
          :model-value="status"
          @update:model-value="
            (value) => {
              status = value as typeof status
              onSearch()
            }
          "
        >
          <SelectTrigger class="h-9 w-[130px] text-[13px]">
            <SelectValue :placeholder="t('admin.solutions.status')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
            <SelectItem value="published">
              {{ t('problems.solutions.status.published') }}
            </SelectItem>
            <SelectItem value="removed">
              {{ t('problems.solutions.status.removed') }}
            </SelectItem>
          </SelectContent>
        </Select>
        <template #actions>
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
        </template>
      </SearchFilterBar>
    </template>

    <PaginatedTable
      :columns="columns"
      :data="items"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      show-size-picker
      :empty-text="t('admin.solutions.empty')"
      :row-click="openDetail"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    />
  </WorkbenchShell>
</template>