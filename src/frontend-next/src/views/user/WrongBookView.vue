<script setup lang="ts">
/**
 * 错题本（/user/wrong-book）：个人中心子页，展示当前用户收藏的题目和锁定记录。
 * 列表展示（沿用题库列表的列驱动表格范式），名称搜索，点击行进入题目详情或查看锁定提示。
 */
import { computed, h, inject, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { LockKeyhole } from '@lucide/vue'
import { listBookmarks, removeBookmark } from '@/api/problems'

import PaginatedTable from '@/components/common/PaginatedTable.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import LockedProblemTitle from '@/components/problem/LockedProblemTitle.vue'
import ProblemTagBadge from '@/components/problem/ProblemTagBadge.vue'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { confirmDialog, message } from '@/utils/feedback'
import { renderSolveMark } from '@/utils/solveMark'
import type { BookmarkItem } from '@/types'

const router = useRouter()
const refreshStats = inject<() => Promise<void>>('refreshStats')
const { t } = useI18n()

const loading = ref(false)
const rows = ref<BookmarkItem[]>([])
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

let active = true
let lockedActionPending = false
onBeforeUnmount(() => { active = false })

function problemHref(row: BookmarkItem): string | undefined {
  if (row.locked) return
  return router.resolve(`/user/wrong-book/${row.id}`).href
}

async function openRow(row: BookmarkItem): Promise<void> {
  if (!row.locked) return
  if (lockedActionPending) return
  lockedActionPending = true
  try {
    const ok = await confirmDialog({
      title: t('wrongBook.locked'),
      content: t('wrongBook.lockedHint'),
      positiveText: t('wrongBook.remove'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok || !active) return
    await removeBookmark(row.id)
    if (!active) return
    void refreshStats?.()
    if (rows.value.length === 1 && rows.value[0]?.id === row.id && page.value > 1) {
      changePage(page.value - 1)
      sync()
    }
    await load()
  } catch (error) {
    if (active) message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    lockedActionPending = false
  }
}

function passRate(row: BookmarkItem): string {
  if (row.locked) return '--'
  const count = row.submission_count ?? 0
  if (!count) return '--'
  return `${Math.round(((row.accepted_count ?? 0) / count) * 100)}%`
}

const columns = computed<AppTableColumn<BookmarkItem>[]>(() => [
  {
    key: 'solved',
    width: '60px',
    title: t('action.status'),
    cell: (row) => row.locked
      ? h(LockKeyhole, { class: 'size-3.5 text-muted-foreground', 'aria-label': t('wrongBook.locked') })
      : renderSolveMark(t, row.solved),
  },
  {
    key: 'title',
    minWidth: 260,
    title: t('problems.list.name'),
    cell: (row) => row.locked
      ? h(LockedProblemTitle, { title: row.title, showLock: false, allowRowClick: true })
      : row.title,
    cellClass: 'font-medium text-[13.5px] whitespace-normal break-words',
  },
  {
    key: 'tags',
    width: '176px',
    title: t('problems.list.tags'),
    cell: (row) => {
      if (row.locked) return '--'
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
    width: '76px',
    title: t('problems.list.difficulty'),
    cell: (row) => row.locked ? '--' : row.difficulty ?? '--',
    cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
  },
  {
    key: 'passRate',
    width: '82px',
    title: t('problems.list.passRate'),
    cell: (row) => passRate(row),
    cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
  },
])

onMounted(load)
</script>

<template>
  <section class="flex min-h-0 w-full flex-1 flex-col gap-3">
    <SearchFilterBar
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
      :empty-text="t('wrongBook.empty')"
      :row-key="(row: BookmarkItem) => row.id"
      :row-href="problemHref"
      :row-click="openRow"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('wrongBook.total', { count: total }) }}</span>
      </template>
    </PaginatedTable>
  </section>
</template>