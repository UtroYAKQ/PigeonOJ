<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, h } from 'vue'
import { useI18n } from 'vue-i18n'

import type { HomeworkAttempt, HomeworkProblem } from '@/api/homework'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    attempts: HomeworkAttempt[]
    problems: HomeworkProblem[]
    total: number
    page: number
    pageSize: number
    loading?: boolean
    emptyText?: string
    showUser?: boolean
  }>(),
  { loading: false, emptyText: '', showUser: false },
)

const emit = defineEmits<{
  'update:page': [page: number]
  open: [attempt: HomeworkAttempt]
}>()

const { t } = useI18n()

const problemMeta = computed(
  () =>
    new Map(
      props.problems.map((problem, index) => [
        problem.id,
        { order: index + 1, title: problem.title },
      ]),
    ),
)

const columns = computed<AppTableColumn<HomeworkAttempt>[]>(() => {
  const cols: AppTableColumn<HomeworkAttempt>[] = [
    {
      key: 'problem',
      title: t('problems.list.name'),
      width: '220px',
      cell: (row) => {
        const meta = problemMeta.value.get(row.problem_id)
        return h('div', { class: 'flex min-w-0 items-center gap-2' }, [
          h(
            'span',
            { class: 'shrink-0 tabular-nums text-muted-foreground' },
            meta ? String(meta.order) : '—',
          ),
          h(OverflowText, { class: 'font-medium', text: meta?.title ?? '—' }),
        ])
      },
    },
  ]
  if (props.showUser) {
    cols.push({
      key: 'user',
      title: t('problemSets.submissions.user'),
      width: '150px',
      cell: (row) => h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
      cellClass: 'font-medium',
    })
  }
  cols.push(
    {
      key: 'status',
      title: t('problems.detail.status'),
      width: '136px',
      cell: (row) =>
        h('div', { class: 'flex flex-wrap items-center gap-1.5' }, [
          h(StatusTag, { status: row.status }),
          ...(row.is_late ? [h(ToneBadge, { tone: 'warning', label: t('teams.hw.late') })] : []),
        ]),
    },
    {
      key: 'score',
      title: t('problems.submission.score'),
      width: '64px',
      align: 'right',
      cell: (row) => String(row.score),
      cellClass: 'tabular-nums',
    },
    {
      key: 'time',
      title: t('problems.submission.time'),
      width: '88px',
      align: 'right',
      cell: (row) => `${row.time_used_ms ?? '-'} ms`,
      cellClass: 'tabular-nums text-muted-foreground',
    },
    {
      key: 'memory',
      title: t('problems.submission.memory'),
      width: '88px',
      align: 'right',
      cell: (row) => `${row.memory_used_kb ?? '-'} KB`,
      cellClass: 'tabular-nums text-muted-foreground',
    },
    { key: 'language', title: t('problems.detail.language'), width: '96px' },
    {
      key: 'created_at',
      title: t('contests.submissions.submitTime'),
      width: '160px',
      cell: (row) => formatDateTime(row.created_at),
      cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
    },
  )
  return cols
})
</script>

<template>
  <ColumnLineList
    :columns="columns"
    :items="attempts"
    :loading="loading"
    :total="total"
    :page="page"
    :page-size="pageSize"
    :show-pager="true"
    :row-click="(row) => emit('open', row)"
    :empty-text="emptyText || t('teams.hw.none')"
    @update:page="emit('update:page', $event)"
  >
    <template #pager-left>
      <span class="tabular-nums">
        {{ t('problemSets.submissions.totalCount', { count: total }) }}
      </span>
    </template>
  </ColumnLineList>
</template>
