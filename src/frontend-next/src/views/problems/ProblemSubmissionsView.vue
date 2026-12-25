<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import OverflowText from '@/components/common/OverflowText.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { getProblem, listProblemSubmissions } from '@/api/problems'
import CompactId from '@/components/common/CompactId.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

import { languageOptions } from '@/constants/languages'
import { SUBMISSION_STATUS_VALUES } from '@/constants/submissionStatus'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { formatDateTime } from '@/utils/format'
import { message } from '@/utils/feedback'
import type { ProblemDetail, ProblemSubmissionItem } from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const problemId = String(route.params.id)
const problem = ref<ProblemDetail | null>(null)
useNavigationCrumbTitle(() => problem.value?.title, 'breadcrumb.problem')
const loading = ref(false)
const list = ref<ProblemSubmissionItem[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage } = usePagination()

const query = reactive({ status: 'all', keyword: '', language: 'all', submitType: 'all' })

/** 提交状态筛选项：覆盖后端全部状态 */
const statusOptions = computed(() =>
  SUBMISSION_STATUS_VALUES.map((value) => ({
    value,
    label: t(`problems.status.${value}`),
  })),
)

const submitTypes = [
  { value: 'homework', labelKey: 'teams.hw.title', tone: 'info' },
  { value: 'practice', labelKey: 'problems.submissionsManage.typePractice', tone: 'primary' },
  { value: 'contest', labelKey: 'problems.submissionsManage.typeContest', tone: 'info' },
  { value: 'verify', labelKey: 'problems.submissionsManage.typeVerify', tone: 'warning' },
] as const

async function loadProblem(): Promise<void> {
  try {
    problem.value = await getProblem(problemId)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.loadFailed'))
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const result = await listProblemSubmissions(problemId, {
      page: page.value,
      page_size: pageSize.value,
      status: query.status === 'all' ? undefined : (query.status as never),
      keyword: query.keyword || undefined,
      language: query.language === 'all' ? undefined : query.language,
      submit_type: query.submitType === 'all' ? undefined : query.submitType,
    })
    list.value = result.items
    total.value = result.total
  } catch (error) {
    message.error(
      error instanceof Error ? error.message : t('problems.submissionsManage.loadFailed'),
    )
  } finally {
    loading.value = false
  }
}

const { sync } = useListQuery(
  [
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    {
      key: 'keyword',
      get: () => query.keyword,
      set: (value: string) => {
        query.keyword = value
      },
      type: 'string',
      defaultValue: '',
    },
    {
      key: 'status',
      get: () => query.status,
      set: (value: string) => {
        query.status = value
      },
      type: 'string',
      defaultValue: 'all',
    },
    {
      key: 'language',
      get: () => query.language,
      set: (value: string) => {
        query.language = value
      },
      type: 'string',
      defaultValue: 'all',
    },
    {
      key: 'submit_type',
      get: () => query.submitType,
      set: (value: string) => {
        query.submitType = value
      },
      type: 'string',
      defaultValue: 'all',
    },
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

function goDetail(row: ProblemSubmissionItem): void {
  router.push(`/admin/problems/${problemId}/submissions/${row.id}`)
}

const pageTitle = computed(() => problem.value?.title ?? t('problems.submissionsManage.title'))

const columns = computed<AppTableColumn<ProblemSubmissionItem>[]>(() => [
  {
    key: 'nickname',
    minWidth: 196,
    title: t('problems.submissionsManage.user'),
    cell: (row) =>
      h('div', {}, [
        h(UserProfileLink, { userId: row.user_id, nickname: row.nickname, class: 'font-medium text-[13px]' }),
        h('div', [h(CompactId, { value: row.user_id, prefix: '#', class: 'text-muted-foreground' })]),
      ]),
  },
  {
    key: 'status',
    title: t('problems.detail.status'),
    width: '140px',
    cell: (row) => h(StatusTag, { status: row.status }),
  },
  {
    key: 'score',
    width: '64px',
    title: t('problems.submission.score'),
    cell: (row) => row.score ?? '-',
    cellClass: 'tabular-nums',
  },
  {
    key: 'time',
    width: '84px',
    title: t('problems.submission.time'),
    cell: (row) => `${row.time_used_ms ?? '-'} ms`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'memory',
    width: '100px',
    title: t('problems.submission.memory'),
    cell: (row) => `${row.memory_used_kb ?? '-'} KB`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  { key: 'language', width: '100px', title: t('problems.detail.language')},
  {
    key: 'submit_type',
    title: t('problems.submissionsManage.type'),
    width: '90px',
    cell: (row) => {
      const meta = submitTypes.find((item) => item.value === row.submit_type)
      return meta ? h(ToneBadge, { tone: meta.tone, label: t(meta.labelKey) }) : row.submit_type
    },
  },
  {
    key: 'created_at',
    width: '152px',
    title: t('problems.submissionsManage.submitTime'),
    cell: (row) => formatDateTime(row.created_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
])

onMounted(() => {
  void loadProblem()
  void load()
})
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <div class="flex min-w-0 items-baseline gap-2">
        <h1 class="text-xl font-semibold leading-tight tracking-tight"><OverflowText :text="pageTitle" /></h1>
        <span class="shrink-0 text-[12px] text-muted-foreground">
          {{ t('problems.submissionsManage.title') }}
        </span>
      </div>
    </template>

    <template #toolbar>
      <div class="space-y-2.5">
        <SearchFilterBar
          :keyword="query.keyword"
          :placeholder="t('problems.submissionsManage.search')"
          @update:keyword="query.keyword = $event"
          @search="onSearch"
          @reset="onSearch"
        >
          <Select v-model="query.language" @update:model-value="onSearch">
            <SelectTrigger class="h-9 w-[160px] text-[13px]">
              <SelectValue :placeholder="t('problems.submissionsManage.allLanguages')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{
                t('problems.submissionsManage.allLanguages')
              }}</SelectItem>
              <SelectItem v-for="item in languageOptions" :key="item.value" :value="item.value">
                {{ item.label }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="query.submitType" @update:model-value="onSearch">
            <SelectTrigger class="h-9 w-[134px] text-[13px]">
              <SelectValue :placeholder="t('problems.submissionsManage.allTypes')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('problems.submissionsManage.allTypes') }}</SelectItem>
              <SelectItem v-for="item in submitTypes" :key="item.value" :value="item.value">
                {{ t(item.labelKey) }}
              </SelectItem>
            </SelectContent>
          </Select>
          <Select v-model="query.status" @update:model-value="onSearch">
            <SelectTrigger class="h-9 w-[140px] text-[13px]">
              <SelectValue :placeholder="t('common.allStatus')" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
              <SelectItem v-for="item in statusOptions" :key="item.value" :value="item.value">
                {{ item.label }}
              </SelectItem>
            </SelectContent>
          </Select>
          <template #actions>
            <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
          </template>
        </SearchFilterBar>
      </div>
    </template>

    <PaginatedTable
      :columns="columns"
      :data="list"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      show-size-picker
      :empty-text="t('problems.submissionsManage.empty')"
      :row-disabled="(row: ProblemSubmissionItem) => !row.can_view_code"
      :row-click="goDetail"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #pager-left>
        <span class="tabular-nums">
          {{ t('problems.submissionsManage.totalCount', { count: total }) }}
        </span>
      </template>
    </PaginatedTable>
  </WorkbenchShell>
</template>
