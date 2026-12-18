<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { TooltipHint } from '@/components/ui/tooltip'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Eye, X } from '@lucide/vue'

import { adminListSubmissions } from '@/api/admin'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'

import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { languageOptions } from '@/constants/languages'
import type { TagType } from '@/constants/dict'
import { SUBMISSION_STATUS_VALUES } from '@/constants/submissionStatus'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { AdminSubmission } from '@/types'

const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const list = ref<AdminSubmission[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const query = reactive({
  keyword: '',
  submitType: 'all',
  status: 'all',
  language: 'all',
  problemScope: 'all',
  problemQuery: '',
  submissionId: '',
  contestTitle: '',
  sourceName: '',
})

/** 提交状态筛选项：覆盖后端全部状态（系统错误 / 运行时错误 / 各类超限均可过滤） */
const statusOptions = computed(() =>
  SUBMISSION_STATUS_VALUES.map((value) => ({
    value,
    label: t(`problems.status.${value}`),
  })),
)

const problemScopeMeta: Record<AdminSubmission['problem_scope'], { labelKey: string; tone: TagType }> =
  {
    global: { labelKey: 'admin.submissions.scopeGlobal', tone: 'info' },
    team: { labelKey: 'admin.submissions.scopeTeam', tone: 'primary' },
    org: { labelKey: 'admin.submissions.scopeOrg', tone: 'warning' },
  }

/** 提交来源筛选项（与行内来源徽标同一套文案） */
const problemScopeOptions = (
  ['global', 'team', 'org'] as Array<AdminSubmission['problem_scope']>
).map((value) => ({ value, label: t(problemScopeMeta[value].labelKey) }))

const submitTypes = [
  { value: 'homework', labelKey: 'teams.hw.title' },
  { value: 'practice', labelKey: 'problems.submissionsManage.typePractice' },
  { value: 'contest', labelKey: 'problems.submissionsManage.typeContest' },
  { value: 'verify', labelKey: 'problems.submissionsManage.typeVerify' },
] as const

const submitTypeMeta: Record<string, { labelKey: string; tone: TagType }> = {
  homework: { tone: 'info', labelKey: 'teams.hw.title' },
  practice: { labelKey: 'problems.submissionsManage.typePractice', tone: 'primary' },
  contest: { labelKey: 'problems.submissionsManage.typeContest', tone: 'info' },
  verify: { labelKey: 'problems.submissionsManage.typeVerify', tone: 'warning' },
}

const searchFields = [
  { key: 'problemQuery', param: 'problem_query', limit: 37 },
  { key: 'submissionId', param: 'submission_id', limit: 37 },
  { key: 'contestTitle', param: 'contest_title', limit: 128 },
  { key: 'sourceName', param: 'source_name', limit: 64 },
] as const

function parseId(raw: string) {
  const value = raw.trim().replace(/^#/, '')
  if (!raw.trim()) return {}
  if (/^[a-f0-9]{8}$/i.test(value)) return { prefix: value }
  if (/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(value)) return { id: value }
  return null
}

async function load(): Promise<void> {
  const problem = parseId(query.problemQuery)
  const submission = parseId(query.submissionId)
  if (!problem || !submission) {
    message.warning(t('admin.submissions.invalidId'))
    return
  }
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await adminListSubmissions({
      page: page.value,
      page_size: pageSize.value,
      submit_type: query.submitType === 'all' ? undefined : query.submitType,
      status: query.status === 'all' ? undefined : query.status,
      language: query.language === 'all' ? undefined : query.language,
      problem_scope:
        query.problemScope === 'all'
          ? undefined
          : (query.problemScope as AdminSubmission['problem_scope']),
      keyword: query.keyword || undefined,
      problem_id: problem.id,
      problem_prefix: problem.prefix,
      submission_id: submission.id,
      submission_prefix: submission.prefix,
      contest_title: query.contestTitle.trim() || undefined,
      source_name: query.sourceName.trim() || undefined,
    })
    if (!isCurrent(seq)) return
    list.value = result.items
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
      key: 'submit_type',
      get: () => query.submitType,
      set: (value: string) => {
        query.submitType = value
      },
      type: 'string',
      defaultValue: 'all',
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
      key: 'problem_scope',
      get: () => query.problemScope,
      set: (value: string) => {
        query.problemScope = value
      },
      type: 'string',
      defaultValue: 'all',
    },
    ...searchFields.map(({ key, param }) => ({
      key: param,
      get: () => query[key],
      set: (value: string) => {
        query[key] = value
      },
      type: 'string' as const,
      defaultValue: '',
    })),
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

function changeSubmitType(value: unknown): void {
  query.submitType = String(value)
  onSearch()
}

function changeStatus(value: unknown): void {
  query.status = String(value)
  onSearch()
}

function changeLanguage(value: unknown): void {
  query.language = String(value)
  onSearch()
}

function changeProblemScope(value: unknown): void {
  query.problemScope = String(value)
  onSearch()
}

/** 提交查看上下文评测详情（复用评测详情组件；返回与面包屑留在提交查看动线） */
function goDetail(row: AdminSubmission): void {
  router.push(`/admin/submissions/problems/${row.problem_id}/submissions/${row.id}`)
}

/** 行内「查看题目」：提交查看上下文只读预览 */
function goProblem(row: AdminSubmission): void {
  router.push(`/admin/submissions/problems/${row.problem_id}/preview`)
}

const columns = computed<AppTableColumn<AdminSubmission>[]>(() => [
  {
    key: 'id',
    title: t('admin.submissions.submissionId'),
    width: '112px',
    cell: (row) => h(TooltipHint, { text: row.id }, {
      default: () => h('code', { tabindex: 0, class: 'text-[12px]' }, `#${row.id.slice(0, 8)}`),
    }),
  },
  {
    key: 'problem_id',
    title: t('admin.submissions.problemId'),
    width: '110px',
    cell: (row) =>
      h(TooltipHint, { text: row.problem_id }, {
        default: () => h('code', { tabindex: 0, class: 'text-[12px] text-muted-foreground' }, `#${row.problem_id.slice(0, 8)}`),
      }),
  },
  {
    key: 'problem_title',
    title: t('admin.submissions.problem'),
    cell: (row) => h(OverflowText, { text: row.problem_title ?? '—', class: 'font-medium' }),
  },
  {
    key: 'problem_scope',
    title: t('admin.submissions.problemSource'),
    width: '104px',
    cell: (row) => {
      const scope = row.problem_scope in problemScopeMeta ? row.problem_scope : 'global'
      const meta = problemScopeMeta[scope]
      const name = [row.org_name, row.team_name].filter(Boolean).join(' / ')
      return h('div', [
        h(ToneBadge, { tone: meta.tone, label: t(meta.labelKey) }),
        name && h(OverflowText, { text: name, class: 'max-w-24 text-xs' }),
      ])
    },
  },
  {
    key: 'contest_title',
    title: t('teams.hw.task'),
    width: '150px',
    cell: (row) => {
      const title = row.homework_title ?? row.contest_title
      if (!title) return '—'
      const info = [row.rule_type, row.contest_phase && t(`teams.hw.${row.contest_phase}`),
        row.is_late && t('teams.hw.late')]
      return h('div', [
        h(OverflowText, { text: title, class: 'max-w-36' }),
        h(OverflowText, { text: info.filter(Boolean).join(' · '), class: 'text-xs text-muted-foreground' }),
      ])
    },
  },
  {
    key: 'nickname',
    title: t('admin.submissions.submitter'),
    width: '140px',
    cell: (row) => h(UserProfileLink, { userId: row.user_id, nickname: row.nickname, class: 'text-[13px]' }),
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
    width: '76px',
    align: 'right',
    cell: (row) => (row.rule_type === 'ACM' ? '—' : row.score ?? '-'),
    cellClass: 'tabular-nums',
  },
  {
    key: 'time',
    title: t('problems.submission.time'),
    width: '96px',
    align: 'right',
    cell: (row) => `${row.time_used_ms ?? '-'} ms`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'memory',
    title: t('problems.submission.memory'),
    width: '104px',
    align: 'right',
    cell: (row) => `${row.memory_used_kb ?? '-'} KB`,
    cellClass: 'tabular-nums text-muted-foreground',
  },
  { key: 'language', title: t('problems.detail.language'), width: '110px' },
  {
    key: 'submit_type',
    title: t('problems.submissionsManage.type'),
    width: '90px',
    cell: (row) => {
      const meta = submitTypeMeta[row.submit_type]
      if (!meta) return row.submit_type
      return h(ToneBadge, { tone: meta.tone, label: t(meta.labelKey) })
    },
  },
  {
    key: 'created_at',
    title: t('problems.submissionsManage.submitTime'),
    width: '160px',
    cell: (row) => formatDateTime(row.created_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'actions',
    title: t('action.view'),
    width: '96px',
    cell: (row) =>
      h(IconActionButton, {
        icon: Eye,
        label: t('admin.submissions.viewProblem'),
        onClick: () => goProblem(row),
      }),
  },
])

onMounted(load)
</script>

<template>
  <WorkbenchShell :title="t('nav.submissionsManage')">
    <template #toolbar>
      <SearchFilterBar
        :keyword="query.keyword"
        :placeholder="t('admin.submissions.searchUser')"
        @update:keyword="query.keyword = $event"
        @search="onSearch"
        @reset="onSearch"
      >
        <Select :model-value="query.submitType" @update:model-value="changeSubmitType">
          <SelectTrigger class="h-9 w-[130px] text-[13px]">
            <SelectValue :placeholder="t('problems.submissionsManage.allTypes')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('problems.submissionsManage.allTypes') }}</SelectItem>
            <SelectItem v-for="item in submitTypes" :key="item.value" :value="item.value">
              {{ t(item.labelKey) }}
            </SelectItem>
          </SelectContent>
        </Select>

        <Select :model-value="query.problemScope" @update:model-value="changeProblemScope">
          <SelectTrigger class="h-9 w-[120px] text-[13px]">
            <SelectValue :placeholder="t('admin.submissions.allSources')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.submissions.allSources') }}</SelectItem>
            <SelectItem v-for="item in problemScopeOptions" :key="item.value" :value="item.value">
              {{ item.label }}
            </SelectItem>
          </SelectContent>
        </Select>

        <Select :model-value="query.status" @update:model-value="changeStatus">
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

        <Select :model-value="query.language" @update:model-value="changeLanguage">
          <SelectTrigger class="h-9 w-[150px] text-[13px]">
            <SelectValue :placeholder="t('problems.submissionsManage.allLanguages')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('problems.submissionsManage.allLanguages') }}</SelectItem>
            <SelectItem v-for="item in languageOptions" :key="item.value" :value="item.value">
              {{ item.label }}
            </SelectItem>
          </SelectContent>
        </Select>

        <div v-for="field in searchFields" :key="field.key" class="relative w-[176px]">
          <Input
            v-model="query[field.key]"
            class="h-9 pr-7 text-[13px]"
            :maxlength="field.limit"
            :placeholder="t(`admin.submissions.${field.key}`)"
            :aria-label="t(`admin.submissions.${field.key}`)"
            @keyup.enter="onSearch"
          />
          <button
            v-if="query[field.key]"
            type="button"
            class="absolute right-1 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded text-muted-foreground hover:bg-muted"
            :aria-label="t('action.clearSearch')"
            @click="query[field.key] = ''; onSearch()"
          >
            <X class="size-3.5" />
          </button>
        </div>

        <template #actions>
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load()" />
        </template>
      </SearchFilterBar>
    </template>

    <!-- 固定列共 1478px，给弹性题目列预留 224px，避免窄屏表头重叠。 -->
    <PaginatedTable
      min-width="1702px"
      :columns="columns"
      :data="list"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      show-size-picker
      :empty-text="t('admin.submissions.empty')"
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
