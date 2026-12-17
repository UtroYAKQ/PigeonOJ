<script setup lang="ts">
import { computed, h, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Info } from '@lucide/vue'

import { ApiError } from '@/api/http'
import { listContestSubmissions } from '@/api/contests'
import { listTeamContestSubmissions } from '@/api/teams'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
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
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { ContestDetail, ContestSubmissionItem } from '@/types'

const props = defineProps<{
  detail: Pick<
    ContestDetail,
    'id' | 'can_manage' | 'end_time' | 'status' | 'submissions_scope' | 'my_registration' | 'problems' | 'rule_type'
  >
  loadVirtualRecords?: (
    query: Parameters<typeof listContestSubmissions>[1],
  ) => ReturnType<typeof listContestSubmissions>
  recordPath?: (row: ContestSubmissionItem) => string
  teamId: string | null
  contextBase: string
  active: boolean
  personalRecords?: ContestSubmissionItem[]
  now?: number
  refreshScope?: () => Promise<void>
}>()

const emit = defineEmits<{ record: [id: string]; refresh: [] }>()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const submissions = ref<ContestSubmissionItem[]>([])
const subsLoading = ref(false)
const loaded = ref(false)
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()

const query = reactive({
  keyword: '',
  language: 'all',
  problemId: 'all',
  status: 'all',
})

/** 展示口径跟随比赛时钟；真正的可见记录范围由接口校验。 */
const currentTime = computed(() => props.now ?? Date.now())
const subsScope = computed<'own' | 'all' | 'personal' | null>(() => {
  if (props.personalRecords !== undefined) return 'personal'
  if (!userStore.isLoggedIn) return null
  const scope = props.detail.submissions_scope
  if (scope) return scope === 'denied' ? null : scope
  // Compatibility with an API version that has no explicit scope.
  if (props.detail.can_manage || props.detail.status === 'finished') return 'all'
  if (props.detail.status === 'running' && props.detail.my_registration === 'registered') {
    return 'own'
  }
  return null
})
const subsLocked = computed(() => !subsScope.value && currentTime.value < new Date(props.detail.end_time).getTime())

const problemOptions = computed(() =>
  props.detail.problems.map((problem) => ({
    value: problem.problem_id,
    label: problem.letter ? `${problem.letter} · ${problem.title}` : problem.title,
  })),
)

/** 提交状态筛选项：覆盖后端全部状态（系统错误 / 运行时错误 / 各类超限均可过滤） */
const statusOptions = computed(() =>
  SUBMISSION_STATUS_VALUES.map((value) => ({
    value,
    label: t(`problems.status.${value}`),
  })),
)

const columns = computed<AppTableColumn<ContestSubmissionItem>[]>(() => {
  const list: AppTableColumn<ContestSubmissionItem>[] = [
    {
      key: 'letter',
      title: t('contests.detail.letter'),
      width: '64px',
      align: 'center',
      cell: (row) => row.letter ?? '--',
      cellClass: 'tabular-nums text-muted-foreground',
    },
    {
      key: 'problem_title',
      title: t('contests.submissions.problem'),
      width: props.loadVirtualRecords ? undefined : '220px',
      cell: (row) =>
        h(
          'span',
          { class: 'block truncate', title: row.problem_title ?? '' },
          row.problem_title ?? '--',
        ),
      cellClass: 'font-medium',
    },
    {
      key: 'nickname',
      title: t('contests.submissions.user'),
      width: props.loadVirtualRecords ? '130px' : '150px',
      cell: (row) => h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
      cellClass: 'font-medium',
    },
    {
      key: 'contest_phase',
      title: t('teams.hw.phase'),
      width: '100px',
      cell: (row) => row.contest_phase ? t(`teams.hw.${row.contest_phase}`) : '—',
    },
    {
      key: 'status',
      title: t('problems.detail.status'),
      width: '130px',
      cell: (row) => h(StatusTag, { status: row.status }),
    },
  ]
  if (props.detail.rule_type !== 'ACM') {
    list.push({
      key: 'score',
      title: t('problems.submission.score'),
      width: '72px',
      align: 'right',
      cell: (row) => row.score ?? '-',
      cellClass: 'tabular-nums',
    })
  }
  list.push(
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
  )
  return props.loadVirtualRecords ? list.filter((col) => col.key !== 'contest_phase') : list
})

async function load(silent = false, retryDenied = true): Promise<void> {
  if (props.personalRecords !== undefined) {
    const items = props.personalRecords.filter(item =>
      (query.problemId === 'all' || item.problem_id === query.problemId) &&
      (query.status === 'all' || item.status === query.status) &&
      (query.language === 'all' || item.language === query.language))
    total.value = items.length
    const start = (page.value - 1) * pageSize.value
    submissions.value = items.slice(start, start + pageSize.value)
    return
  }
  const seq = beginLoad()
  subsLoading.value = !silent
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      keyword: query.keyword || undefined,
      language: query.language === 'all' ? undefined : query.language,
      problem_id: query.problemId === 'all' ? undefined : query.problemId,
      status: query.status === 'all' ? undefined : query.status,
    }
    const result = await (props.loadVirtualRecords
      ? props.loadVirtualRecords(params)
      : props.teamId
        ? listTeamContestSubmissions(props.teamId, props.detail.id, params)
        : listContestSubmissions(props.detail.id, params))
    if (!isCurrent(seq)) return
    submissions.value = result.items
    total.value = result.total
    loaded.value = true
  } catch (error) {
    if (!isCurrent(seq)) return
    if (retryDenied && props.refreshScope && error instanceof ApiError && error.httpStatus === 403) {
      await props.refreshScope()
      if (isCurrent(seq) && props.active && subsScope.value) await load(silent, false)
      return
    }
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) subsLoading.value = false
  }
}

watch(() => props.personalRecords, records => {
  if (records !== undefined) void load()
})

async function refreshList(): Promise<void> {
  const scope = subsScope.value
  await props.refreshScope?.()
  if (subsScope.value === scope && scope) void load(false, false)
}

function onSearch(): void {
  resetPage()
  void load()
}

function openSubmission(row: ContestSubmissionItem): void {
  if (props.personalRecords !== undefined) return emit('record', row.id)
  void router.push(props.recordPath?.(row) ?? `${props.contextBase}/submissions/${row.id}`)
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  void load()
}

watch(
  [() => props.active, subsScope],
  ([active, scope], [, previousScope]) => {
    if (scope !== previousScope) {
      // 比赛结束时重新加载，防止旧「仅自己」响应覆盖赛后列表。
      beginLoad()
      submissions.value = []
      total.value = 0
      resetPage()
      query.keyword = ''
      subsLoading.value = false
      loaded.value = false
    }
    if (active && scope && !loaded.value) void load()
  },
  { immediate: true },
)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <InlineNotice v-if="subsLocked" :icon="Info">
      {{ t('contests.submissions.hiddenDuringContest') }}
    </InlineNotice>
    <InlineNotice v-else-if="!subsScope" :icon="Info">
      {{ t('contests.submissions.loginRequired') }}
    </InlineNotice>

    <template v-else>
      <InlineNotice v-if="subsScope === 'own'" :icon="Info">
        {{ t('contests.submissions.ownDuringContest') }}
      </InlineNotice>
      <SearchFilterBar
        :show-search="subsScope === 'all'"
        :keyword="query.keyword"
        :placeholder="t('contests.submissions.search')"
        @update:keyword="query.keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <Select v-model="query.problemId" @update:model-value="onSearch">
          <SelectTrigger class="h-9 w-[190px] text-[13px]">
            <SelectValue :placeholder="t('contests.submissions.allProblems')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('contests.submissions.allProblems') }}</SelectItem>
            <SelectItem v-for="item in problemOptions" :key="item.value" :value="item.value">
              {{ item.label }}
            </SelectItem>
          </SelectContent>
        </Select>

        <Select v-model="query.language" @update:model-value="onSearch">
          <SelectTrigger class="h-9 w-[150px] text-[13px]">
            <SelectValue :placeholder="t('contests.submissions.allLanguages')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('contests.submissions.allLanguages') }}</SelectItem>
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
          <RefreshButton :loading="subsLoading" :label="t('action.refresh')" @click="personalRecords ? emit('refresh') : refreshList()" />
        </template>
      </SearchFilterBar>

      <PaginatedTable
        :columns="columns"
        :data="submissions"
        :loading="subsLoading"
        :total="total"
        :page="page"
        :page-size="pageSize"
        :empty-text="t('contests.submissions.empty')"
        :row-click="openSubmission"
        @update:page="onPageChange"
      >
        <template #pager-left>
          <span class="tabular-nums">
            {{ t('contests.submissions.totalCount', { count: total }) }}
          </span>
        </template>
      </PaginatedTable>
    </template>
  </div>
</template>
