<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { listActiveTags, listProblems } from '@/api/problems'
import FilterCheckbox from '@/components/common/FilterCheckbox.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'

import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ProblemTagBadge from '@/components/problem/ProblemTagBadge.vue'
import ProblemTagFilter from '@/components/problem/ProblemTagFilter.vue'
import { Input } from '@/components/ui/input'
import { usePagination } from '@/composables/usePagination'
import { useListQuery } from '@/composables/useListQuery'
import { canPrefetch } from '@/router/prefetch'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { renderSolveMark } from '@/utils/solveMark'

import type { ProblemSummary, ProblemTagItem } from '@/types'

const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const loading = ref(false)
const problems = ref<ProblemSummary[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const keyword = ref('')
const tags = ref<string[]>([])
const difficultyMin = ref<string | number>('')
const difficultyMax = ref<string | number>('')
const mineOnly = ref(false)
const tagOptions = ref<ProblemTagItem[]>([])

/** 标签列展示偏好：本地持久化，默认展示 */
const SHOW_TAGS_STORAGE_KEY = 'pigeonoj.problems.showTags'

function readShowTags(): boolean {
  try {
    return localStorage.getItem(SHOW_TAGS_STORAGE_KEY) !== '0'
  } catch {
    return true
  }
}

const showTags = ref(readShowTags())

function onToggleTags(value: boolean): void {
  showTags.value = value
  try {
    localStorage.setItem(SHOW_TAGS_STORAGE_KEY, value ? '1' : '0')
  } catch {
    /* 持久化不可用时仅保留当前会话状态 */
  }
}

function onToggleMine(value: boolean): void {
  mineOnly.value = value
  onSearch()
}

/**
 * 进入题库后才按行悬停 / 聚焦意图预取共用写题页与编辑器。
 * 省流量 / 慢网不预取；失败允许下次意图重试，不影响正常导航。
 */
let prefetchedProblem = false
function prefetchProblem(): void {
  if (prefetchedProblem || !canPrefetch()) return
  prefetchedProblem = true
  void Promise.all([
    import('@/views/problems/ProblemDetailView.vue'),
    import('@/components/common/CodeEditorImpl.vue'),
  ]).catch(() => { prefetchedProblem = false })
}

const isManager = computed(() => userStore.isAdmin)

function numeric(value: string | number): number | undefined {
  if (value === '') return undefined
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : undefined
}

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await listProblems({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
      tag: tags.value.length ? tags.value : undefined,
      mine: mineOnly.value || undefined,
      difficulty_min: numeric(difficultyMin.value),
      difficulty_max: numeric(difficultyMax.value),
    })
    if (!isCurrent(seq)) return
    problems.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
    message.error(error instanceof Error ? error.message : t('problems.list.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

const { sync } = useListQuery(
  [
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
    { key: 'mine_only', ref: mineOnly, type: 'boolean', defaultValue: false },
    { key: 'tag', ref: tags, type: 'string-array', defaultValue: [] },
    { key: 'difficulty_min', ref: difficultyMin, type: 'string', defaultValue: '' },
    { key: 'difficulty_max', ref: difficultyMax, type: 'string', defaultValue: '' },
  ],
  { onChange: () => void load() },
)

async function loadTags(): Promise<void> {
  try {
    tagOptions.value = await listActiveTags()
  } catch {
    /* 标签加载失败不阻塞列表 */
  }
}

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

function passRate(row: ProblemSummary): string {
  const count = row.submission_count ?? 0
  if (!count) return '--'
  return `${Math.round(((row.accepted_count ?? 0) / count) * 100)}%`
}

onMounted(() => {
  void load()
  void loadTags()
})

const columns = computed<AppTableColumn<ProblemSummary>[]>(() => {
  const list: AppTableColumn<ProblemSummary>[] = [
    {
      key: 'solved',
      width: '60px',
      title: t('action.status'),
      cell: (row) => renderSolveMark(t, row.solved),
    },
    {
      key: 'title',
      minWidth: 300,
      title: t('problems.list.name'),
      cell: (row) => row.title,
      cellClass: 'font-medium text-[13.5px] whitespace-normal break-words',
    },
  ]

  if (showTags.value) {
    list.push({
      key: 'tags',
      minWidth: 260,
      maxWidth: 560,
      title: t('problems.list.tags'),
      cell: (row) => {
        const items = row.tags ?? []
        if (!items.length) return '--'
        return h(
          'div',
          { class: 'flex flex-wrap gap-1 py-0.5' },
          items.map((tagItem) => h(ProblemTagBadge, { key: tagItem.id, tag: tagItem })),
        )
      },
    })
  }

  list.push(
    {
      key: 'limits',
      width: '150px',
      title: t('problems.list.limits'),
      cell: (row) => `${row.time_limit_ms} ms / ${row.memory_limit_mb} MB`,
      cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
    },
    {
      key: 'difficulty',
      width: '76px',
      title: t('problems.list.difficulty'),
      cell: (row) => row.difficulty ?? '--',
      cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
    },
    {
      key: 'passRate',
      width: '82px',
      title: t('problems.list.passRate'),
      cell: (row) => passRate(row),
      cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
    },
  )

  return list
})
</script>

<template>
  <WorkbenchShell :title="t('nav.problems')">
    <template #toolbar>
      <SearchFilterBar
        :keyword="keyword"
        :placeholder="t('problems.list.search')"
        search-width="300px"
        @update:keyword="keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <ProblemTagFilter v-model="tags" :options="tagOptions" @update:model-value="onSearch" />

        <div class="flex items-center gap-1.5">
          <Input
            v-model="difficultyMin"
            type="number"
            min="0"
            :placeholder="t('problems.list.difficultyMin')"
            class="h-9 w-[100px] text-[12.5px]"
          />
          <span class="text-muted-foreground">—</span>
          <Input
            v-model="difficultyMax"
            type="number"
            min="0"
            :placeholder="t('problems.list.difficultyMax')"
            class="h-9 w-[100px] text-[12.5px]"
          />
        </div>

        <template #actions>
          <FilterCheckbox
            :model-value="showTags"
            :label="t('problems.list.showTags')"
            @update:model-value="onToggleTags"
          />
          <FilterCheckbox
            v-if="isManager"
            :model-value="mineOnly"
            :label="t('problems.list.mineOnly')"
            @update:model-value="onToggleMine"
          />
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
        </template>
      </SearchFilterBar>
    </template>

    <PaginatedTable
      :columns="columns"
      :data="problems"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      :empty-text="t('problems.list.empty')"
      :row-href="(row: ProblemSummary) => router.resolve(`/problems/${row.id}`).href"
      :row-hover="prefetchProblem"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('problems.list.totalCount', { count: total }) }}</span>
      </template>
    </PaginatedTable>
  </WorkbenchShell>
</template>
