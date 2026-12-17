<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'

import { adminListTeamHomeworks, type TeamHomeworkAdminRow } from '@/api/admin'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import HomeworkStatusBadge from '@/components/teams/HomeworkStatusBadge.vue'
import { formatDateTime } from '@/utils/format'
import { useTeamModuleList } from './useTeamModuleList'

const props = defineProps<{ teamId: string }>()
const emit = defineEmits<{ open: [id: string] }>()

const { t } = useI18n()
const { loading, rows, keyword, page, pageSize, total, load, onSearch, onPage, onPageSize } =
  useTeamModuleList<TeamHomeworkAdminRow>((query) => adminListTeamHomeworks(props.teamId, query))

const now = ref(Date.now())
let clockTimer: number | null = null

const columns = computed<AppTableColumn<TeamHomeworkAdminRow>[]>(() => [
  {
    key: 'title',
    title: t('teams.hw.name'),
    cell: (row) => h('span', { class: 'font-medium' }, row.title),
  },
  {
    key: 'problem_count',
    title: t('admin.teams.homeworkProblems'),
    width: '72px',
    align: 'center',
    cell: (row) => String(row.problem_count),
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'member_count',
    title: t('admin.teams.homeworkMembers'),
    width: '72px',
    align: 'center',
    cell: (row) => String(row.member_count),
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'starts_at',
    title: t('teams.hw.start'),
    width: '158px',
    cell: (row) => formatDateTime(row.starts_at),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'due_at',
    title: t('teams.hw.due'),
    width: '158px',
    cell: (row) => formatDateTime(row.due_at),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'allow_late',
    title: t('teams.hw.late'),
    width: '88px',
    cell: (row) => t(row.allow_late ? 'teams.hw.allowed' : 'teams.hw.notAllowed'),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'status',
    title: t('problems.detail.status'),
    width: '108px',
    cell: (row) =>
      h(HomeworkStatusBadge, {
        startsAt: row.starts_at,
        dueAt: row.due_at,
        now: now.value,
      }),
  },
])

onMounted(() => {
  void load()
  clockTimer = window.setInterval(() => {
    now.value = Date.now()
  }, 30_000)
})

onBeforeUnmount(() => {
  if (clockTimer !== null) window.clearInterval(clockTimer)
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      :keyword="keyword"
      :placeholder="t('admin.teams.homeworkSearch')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <template #actions>
        <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
      </template>
    </SearchFilterBar>

    <PaginatedTable
      :columns="columns"
      :row-click="(row) => emit('open', row.id)"
      :data="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[10, 20, 50]"
      show-size-picker
      :empty-text="t('admin.teams.homeworksEmpty')"
      @update:page="onPage"
      @update:page-size="onPageSize"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('teams.hw.totalCount', { count: total }) }}</span>
      </template>
    </PaginatedTable>
  </div>
</template>
