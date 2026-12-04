<script setup lang="ts">
/**
 * 错题本（/user/wrong-book）：个人中心子页，展示当前用户收藏且仍可见的题目。
 * 列表展示（沿用题库列表的列驱动表格范式），名称搜索，点击行进入题目详情。
 */
import { computed, h, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { listBookmarks } from '@/api/problems'
import PageShell from '@/components/common/PageShell.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ProblemTagBadge from '@/components/problem/ProblemTagBadge.vue'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { renderSolveMark } from '@/utils/solveMark'
import type { ProblemSummary } from '@/types'

const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const rows = ref<ProblemSummary[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const keyword = ref('')

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await listBookmarks({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
    })
    if (!isCurrent(seq)) return
    rows.value = result.items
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
  ],
  { onChange: () => void load() },
)

function onSearch(): void {
  resetPage()
  sync()
  void load()
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  sync()
  void load()
}

function onPageSizeChange(value: number): void {
  changeSize(value)
  sync()
  void load()
}

function passRate(row: ProblemSummary): string {
  const count = row.submission_count ?? 0
  if (!count) return '--'
  return `${Math.round(((row.accepted_count ?? 0) / count) * 100)}%`
}

const columns = computed<AppTableColumn<ProblemSummary>[]>(() => [
  {
    key: 'solved',
    title: t('action.status'),
    width: '64px',
    align: 'center',
    cell: (row) => renderSolveMark(t, row.solved),
  },
  {
    key: 'title',
    title: t('problems.list.name'),
    cell: (row) => row.title,
    cellClass: 'font-medium text-[13.5px] whitespace-normal break-words',
  },
  {
    key: 'tags',
    title: t('problems.list.tags'),
    width: '220px',
    cell: (row) => {
      const items = row.tags ?? []
      if (!items.length) return '--'
      return h(
        'div',
        { class: 'flex flex-wrap gap-1 py-0.5' },
        items.map((tagItem) => h(ProblemTagBadge, { key: tagItem.id, tag: tagItem })),
      )
    },
  },
  {
    key: 'difficulty',
    title: t('problems.list.difficulty'),
    width: '90px',
    align: 'center',
    cell: (row) => row.difficulty ?? '--',
    cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
  },
  {
    key: 'passRate',
    title: t('problems.list.passRate'),
    width: '100px',
    align: 'right',
    cell: (row) => passRate(row),
    cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
  },
])

onMounted(load)
</script>

<template>
  <PageShell :title="t('wrongBook.title')" fill>
    <section class="flex min-h-0 w-full flex-1 flex-col gap-3">
      <SearchFilterBar
        fill
        :keyword="keyword"
        :placeholder="t('wrongBook.search')"
        @update:keyword="keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      />

      <PaginatedTable
        :columns="columns"
        :data="rows"
        :loading="loading"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :page-sizes="[20, 50, 100]"
        min-width="720px"
        :empty-text="t('wrongBook.empty')"
        :row-click="(row: ProblemSummary) => router.push(`/user/wrong-book/${row.id}`)"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      >
        <template #pager-left>
          <span class="tabular-nums">{{ t('wrongBook.total', { count: total }) }}</span>
        </template>
      </PaginatedTable>
    </section>
  </PageShell>
</template>