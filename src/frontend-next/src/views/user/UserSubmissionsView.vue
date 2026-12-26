<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
/** 最近提交（/user/submissions）：分页表格，数据来自 GET /users/me/submissions。 */
import { computed, h, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { getMySubmissions } from '@/api/users'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import LockedProblemTitle from '@/components/problem/LockedProblemTitle.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { submissionStatusTagType } from '@/constants/submissionStatus'
import { SUBMISSION_CONTEXT_META } from '@/constants/submissionContext'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { UserRecentSubmission } from '@/types'

const { t } = useI18n()
const router = useRouter()

const loading = ref(false)
const rows = ref<UserRecentSubmission[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await getMySubmissions({ page: page.value, page_size: pageSize.value })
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
  ],
  { onChange: () => void load() },
)

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  sync()
  void load()
}

function onPageSizeChange(value: number): void {
  if (value === pageSize.value) return
  changeSize(value)
  resetPage()
  sync()
  void load()
}

function statusTone(status: string): 'success' | 'info' | 'warning' | 'danger' {
  const tone = submissionStatusTagType(status)
  if (tone === 'success') return 'success'
  if (tone === 'info') return 'info'
  if (tone === 'warning') return 'warning'
  return 'danger'
}

/** 整行：进入个人中心提交详情子路由 */
function openSubmission(row: UserRecentSubmission): void {
  void router.push(`/user/submissions/${row.id}`)
}

/** 题目名：保留个人中心写题上下文，在新标签页打开。 */
function problemHref(row: UserRecentSubmission): string {
  return router.resolve(`/user/problems/${row.problem_id}`).href
}

const columns = computed<AppTableColumn<UserRecentSubmission>[]>(() => [
  {
    key: 'problem_title',
    minWidth: 248,
    title: t('userStats.problem'),
    cell: (row) =>
      row.locked ? h(LockedProblemTitle, { title: row.problem_title }) : h(
        'a',
        {
          href: problemHref(row),
          target: '_blank',
          rel: 'noopener',
          class: 'inline-block max-w-full whitespace-normal text-left font-medium no-underline',
          onKeydown: (event: KeyboardEvent) => event.stopPropagation(),
          onClick: (event: MouseEvent) => event.stopPropagation(),
          onAuxclick: (event: MouseEvent) => event.stopPropagation(),
        },
        [h(OverflowText, { text: row.problem_title ?? '', focusable: false })],
      ),
  },
  {
    key: 'context_type',
    title: t('admin.submissions.problemSource'),
    width: '120px',
    cell: (row) => {
      if (row.submit_type === 'homework') return t('teams.hw.title')
      if (row.contest_phase) return t(`teams.hw.${row.contest_phase}`)
      const meta = SUBMISSION_CONTEXT_META[row.context_type]
      return meta ? t(meta.labelKey) : '—'
    },
  },
  {
    key: 'status',
    title: t('userStats.status'),
    width: '120px',
    cell: (row) =>
      h(ToneBadge, {
        tone: statusTone(row.status),
        label: t(`problems.status.${row.status}`),
      }),
  },
  {
    key: 'language',
    width: '100px',
    title: t('userStats.language'),
    cell: (row) => h('code', { class: 'text-[12px] text-muted-foreground' }, row.language),
  },
  {
    key: 'created_at',
    width: '152px',
    title: t('userStats.submittedAt'),
    cell: (row) =>
      h('span', { class: 'tabular-nums text-muted-foreground' }, formatDateTime(row.created_at)),
  },
])

void load()
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col">
    <PaginatedTable
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      :empty-text="t('userStats.noSubmissions')"
      :row-key="(row: UserRecentSubmission) => row.id"
      :row-click="openSubmission"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('userStats.totalCount', { count: total }) }}</span>
      </template>
    </PaginatedTable>
  </div>
</template>