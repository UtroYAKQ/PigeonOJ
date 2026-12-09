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
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { usePagination } from '@/composables/usePagination'
import { useListQuery } from '@/composables/useListQuery'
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
const tag = ref('all')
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
 * 行悬停 / 聚焦时预取写题页与编辑器 chunk。
 * 点击后路由组件和 CodeMirror 都已命中浏览器缓存，避免「点开才开始下载」。
 * 每个题目只预取一次；模块缓存保证重复调用无副作用。
 */
const prefetchedProblems = new Set<string>()
function prefetchProblem(row: ProblemSummary): void {
  if (prefetchedProblems.has(row.id)) return
  prefetchedProblems.add(row.id)
  void import('@/views/problems/ProblemDetailView.vue')
  void import('@/components/common/CodeEditorImpl.vue')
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
      tag: tag.value === 'all' ? undefined : tag.value,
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
    { key: 'tag', ref: tag, type: 'string', defaultValue: 'all' },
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
  ]

  if (showTags.value) {
    list.push({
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
    })
  }

  list.push(
    {
      key: 'limits',
      title: t('problems.list.limits'),
      width: '170px',
      cell: (row) => `${row.time_limit_ms} ms / ${row.memory_limit_mb} MB`,
      cellClass: 'tabular-nums text-[12.5px] text-muted-foreground',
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
        <Select v-model="tag" @update:model-value="onSearch">
          <SelectTrigger class="h-9 w-[154px] text-[13px]">
            <SelectValue :placeholder="t('problems.list.allTags')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('problems.list.allTags') }}</SelectItem>
            <SelectItem v-for="item in tagOptions" :key="item.id" :value="item.name">
              {{ item.name }}
            </SelectItem>
          </SelectContent>
        </Select>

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
      min-width="880px"
      :empty-text="t('problems.list.empty')"
      :row-click="(row: ProblemSummary) => router.push(`/problems/${row.id}`)"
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
