<script setup lang="ts">
import { computed, h } from 'vue'
import { useI18n } from 'vue-i18n'

import ColumnLineList from '@/components/common/ColumnLineList.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { renderSolveMark } from '@/utils/solveMark'
import type { ProblemSetItem } from '@/types'

const props = withDefaults(
  defineProps<{
    items: ProblemSetItem[]
    total?: number
    page?: number
    pageSize?: number
    offset?: number
    loading?: boolean
    showTeamStats?: boolean
    emptyText?: string
    problemHref: (item: ProblemSetItem) => string | undefined
  }>(),
  { total: 0, page: 1, pageSize: 20, offset: 0, loading: false, showTeamStats: false, emptyText: '' },
)

const emit = defineEmits<{
  'update:page': [page: number]
  'update:pageSize': [pageSize: number]
}>()
const { t } = useI18n()

function limits(item: ProblemSetItem): string {
  return `${item.time_limit_ms ?? '--'} ms / ${item.memory_limit_mb ?? '--'} MB`
}

function difficulty(item: ProblemSetItem): string {
  return (item.difficulty ?? null) === null ? '--' : String(item.difficulty)
}

const columns = computed<AppTableColumn<ProblemSetItem>[]>(() => [
  {
    key: 'order',
    title: t('problemSets.detail.orderLabel'),
    width: '64px',
    cell: (_item, index) => String(props.offset + index + 1),
    cellClass: 'text-[12px] tabular-nums text-muted-foreground',
  },
  {
    key: 'solved',
    title: '',
    width: '52px',
    cell: (item) => renderSolveMark(t, item.solved),
  },
  {
    key: 'title',
    minWidth: 240,
    title: t('problemSets.list.titleLabel'),
    cell: (item) => item.unavailable
      ? h('span', { class: 'inline-flex flex-wrap items-center gap-2' }, [
          h('span', { class: 'text-muted-foreground' }, item.title),
          h(ToneBadge, { tone: 'warning', label: t('problemSets.detail.unavailable') }),
        ])
      : item.title,
    cellClass: 'font-medium',
  },
  {
    key: 'limits',
    width: '148px',
    title: t('problems.list.limits'),
    cell: (item) => limits(item),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'difficulty',
    width: '76px',
    title: t('problemSets.detail.difficulty'),
    cell: (item) => difficulty(item),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  ...(props.showTeamStats ? [{
    key: 'teamStats',
    width: '144px',
    title: t('problemSets.detail.teamStats'),
    align: 'center' as const,
    cell: (item: ProblemSetItem) => item.can_open === false || item.accepted_count == null || item.submission_count == null
      ? '--'
      : `${item.accepted_count}/${item.submission_count}`,
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  }] : []),
])
</script>

<template>
  <ColumnLineList
    :columns="columns"
    :items="props.items"
    :total="props.total"
    :page="props.page"
    :page-size="props.pageSize"
    :show-pager="true"
    :loading="props.loading"
    :row-href="problemHref"
    :row-disabled="(item) => item.can_open === false"
    :empty-text="emptyText || t('problemSets.detail.empty')"
    @update:page="emit('update:page', $event)"
    @update:page-size="emit('update:pageSize', $event)"
  />
</template>
