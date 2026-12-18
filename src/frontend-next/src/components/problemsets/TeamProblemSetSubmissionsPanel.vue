<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { listTeamProblemSetSubmissions } from '@/api/teams'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import StatusTag from '@/components/common/StatusTag.vue'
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
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { ProblemSetItem, TeamSetSubmissionItem } from '@/types'

const props = defineProps<{
  teamId: string
  setId: string
  active: boolean
  problems: ProblemSetItem[]
}>()

const router = useRouter()
const { t } = useI18n()

const submissions = ref<TeamSetSubmissionItem[]>([])
const subsLoading = ref(false)
const loaded = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } =
  usePagination()

const query = reactive({
  keyword: '',
  language: 'all',
  problemId: 'all',
  status: 'all',
})

const problemOptions = computed(() =>
  props.problems.map((problem, index) => ({
    value: problem.problem_id,
    label: `${index + 1} · ${problem.title}`,
  })),
)

const statusOptions = computed(() =>
  SUBMISSION_STATUS_VALUES.map((value) => ({
    value,
    label: t(`problems.status.${value}`),
  })),
)

const columns = computed<AppTableColumn<TeamSetSubmissionItem>[]>(() => [
  {
    key: 'problem',
    title: t('problemSets.submissions.problem'),
    width: '240px',
    cell: (row) =>
      h('div', { class: 'flex min-w-0 items-center gap-2' }, [
        h(
          'span',
          { class: 'shrink-0 tabular-nums text-muted-foreground' },
          row.problem_order ? String(row.problem_order) : '--',
        ),
        h(OverflowText, { text: row.problem_title || '--' }),
      ]),
  },
  {
    key: 'user',
    title: t('problemSets.submissions.user'),
    width: '170px',
    cell: (row) =>
      h(
        UserProfileLink,
        {
          userId: row.user_id,
          nickname: row.nickname,
          class:
            'flex min-w-0 items-center gap-2 transition-colors hover:text-primary',
        },
        () => [
          h(BaseAvatar, { src: row.avatar_url, name: row.nickname, size: 24 }),
          h(OverflowText, { text: row.nickname, focusable: false }),
        ],
      ),
  },
  {
    key: 'status',
    title: t('problems.detail.status'),
    width: '130px',
    cell: (row) => h(StatusTag, { status: row.status }),
  },
  {
    key: 'score',
    title: t('problems.submission.score'),
    width: '72px',
    align: 'right',
    cell: (row) => row.score ?? '-',
    cellClass: 'tabular-nums',
  },
  {
    key: 'time',
    title: t('problems.submission.time'),
    width: '100px',
    align: 'right',
    cell: (row) => `${row.time_used_ms ?? '-'} ms`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'memory',
    title: t('problems.submission.memory'),
    width: '100px',
    align: 'right',
    cell: (row) => `${row.memory_used_kb ?? '-'} KB`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  { key: 'language', title: t('problems.detail.language'), width: '110px' },
  {
    key: 'created_at',
    title: t('contests.submissions.submitTime'),
    width: '170px',
    cell: (row) => formatDateTime(row.created_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
])

async function load(silent = false): Promise<void> {
  const seq = beginLoad()
  subsLoading.value = !silent
  try {
    const result = await listTeamProblemSetSubmissions(props.teamId, props.setId, {
      page: page.value,
      page_size: pageSize.value,
      keyword: query.keyword || undefined,
      language: query.language === 'all' ? undefined : query.language,
      problem_id: query.problemId === 'all' ? undefined : query.problemId,
      status: query.status === 'all' ? undefined : query.status,
    })
    if (!isCurrent(seq)) return
    submissions.value = result.items
    total.value = result.total
    loaded.value = true
  } catch (error) {
    if (!isCurrent(seq)) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) subsLoading.value = false
  }
}

function onSearch(): void {
  resetPage()
  void load()
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  void load()
}

function openSubmission(row: TeamSetSubmissionItem): void {
  void router.push(`/teams/${props.teamId}/sets/${props.setId}/submissions/${row.id}`)
}

watch(
  () => props.active,
  () => {
    if (props.active && !loaded.value) void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      :keyword="query.keyword"
      :placeholder="t('problemSets.submissions.search')"
      @update:keyword="query.keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <Select v-model="query.problemId" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[190px] text-[13px]">
          <SelectValue :placeholder="t('problemSets.submissions.allProblems')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('problemSets.submissions.allProblems') }}</SelectItem>
          <SelectItem v-for="item in problemOptions" :key="item.value" :value="item.value">
            {{ item.label }}
          </SelectItem>
        </SelectContent>
      </Select>

      <Select v-model="query.language" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[150px] text-[13px]">
          <SelectValue :placeholder="t('problemSets.submissions.allLanguages')" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{{ t('problemSets.submissions.allLanguages') }}</SelectItem>
          <SelectItem v-for="item in languageOptions" :key="item.value" :value="item.value">
            {{ item.label }}
          </SelectItem>
        </SelectContent>
      </Select>

      <Select v-model="query.status" @update:model-value="onSearch">
        <SelectTrigger class="h-9 w-[132px] text-[13px]">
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
        <RefreshButton :loading="subsLoading" :label="t('action.refresh')" @click="load()" />
      </template>
    </SearchFilterBar>

    <PaginatedTable
      :columns="columns"
      :data="submissions"
      :loading="subsLoading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t('problemSets.submissions.empty')"
      :row-click="openSubmission"
      @update:page="onPageChange"
    >
      <template #pager-left>
        <span class="tabular-nums">
          {{ t('problemSets.submissions.totalCount', { count: total }) }}
        </span>
      </template>
    </PaginatedTable>
  </div>
</template>