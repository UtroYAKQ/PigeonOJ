<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, h, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useTimestamp } from '@vueuse/core'
import { Settings2 } from '@lucide/vue'

import { adminListHomeworks, type AdminHomeworkRow, type HomeworkStatus } from '@/api/admin'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import ErrorState from '@/components/common/ErrorState.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import HomeworkStatusBadge from '@/components/teams/HomeworkStatusBadge.vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useAdminPagedList } from './useAdminPagedList'
import { formatDateTime } from '@/utils/format'
import AdminHomeworkSettingsDialog from './AdminHomeworkSettingsDialog.vue'

const { t } = useI18n()
const router = useRouter()
const now = useTimestamp({ interval: 30000 })
const editing = ref<AdminHomeworkRow | null>(null)
const status = ref<HomeworkStatus | 'all'>('all')
const late = ref<'all' | 'yes' | 'no'>('all')
const {
  rows,
  loading,
  failure,
  draft,
  page,
  pageSize,
  sizes,
  total,
  load,
  search,
  filter,
  onPage,
  onSize,
} = useAdminPagedList(
  [
    {
      key: 'status',
      ref: status,
      defaultValue: 'all',
      parse: (v) => (v === 'scheduled' || v === 'running' || v === 'closed' ? v : 'all'),
    },
    {
      key: 'late',
      ref: late,
      defaultValue: 'all',
      parse: (v) => (v === 'yes' || v === 'no' ? v : 'all'),
    },
  ],
  (args) =>
    adminListHomeworks({
      ...args,
      status: status.value === 'all' ? undefined : status.value,
      allow_late: late.value === 'all' ? undefined : late.value === 'yes',
    }),
)

function open(row: AdminHomeworkRow): void {
  void router.push(`/admin/homeworks/${row.id}`)
}

const columns = computed<AppTableColumn<AdminHomeworkRow>[]>(() => [
  {
    key: 'title',
    title: t('teams.hw.name'),
    cell: (row) => h(OverflowText, { text: row.title, class: 'font-medium' }),
  },
  {
    key: 'team',
    title: t('admin.teams.team'),
    width: '17%',
    cell: (row) =>
      h('div', { class: 'min-w-0' }, [
        h(OverflowText, { text: row.team_name }),
        h(OverflowText, {
          text: row.team_status === 'disbanded' ? t('admin.teams.statusDisbanded') : row.org_name,
          class: 'text-xs text-muted-foreground',
        }),
      ]),
  },
  { key: 'creator_nickname', title: t('admin.homeworks.creator'), width: '10%' },
  {
    key: 'problem_count',
    title: t('admin.teams.homeworkProblems'),
    width: '68px',
    align: 'center',
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'member_count',
    title: t('admin.teams.homeworkMembers'),
    width: '68px',
    align: 'center',
    cellClass: 'tabular-nums text-muted-foreground',
  },
  {
    key: 'period',
    title: t('admin.homeworks.period'),
    width: '164px',
    cell: (row) =>
      h('div', [h('div', formatDateTime(row.starts_at)), h('div', formatDateTime(row.due_at))]),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'allow_late',
    title: t('teams.hw.late'),
    width: '74px',
    cell: (row) => t(row.allow_late ? 'teams.hw.allowed' : 'teams.hw.notAllowed'),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'status',
    title: t('action.status'),
    width: '98px',
    cell: (row) =>
      h(HomeworkStatusBadge, { startsAt: row.starts_at, dueAt: row.due_at, now: now.value }),
  },
  {
    key: 'settings',
    title: t('action.edit'),
    width: '60px',
    align: 'center',
    cell: (row) =>
      row.team_status === 'active'
        ? h(IconActionButton, {
            icon: Settings2,
            label: t('admin.homeworks.settings'),
            onClick: () => {
              editing.value = row
            },
          })
        : '—',
  },
])
</script>

<template>
  <WorkbenchShell :title="t('nav.homeworksManage')">
    <template #toolbar>
      <SearchFilterBar
        v-model:keyword="draft"
        :placeholder="t('admin.homeworks.search')"
        search-width="300px"
        @search="search"
        @reset="search"
      >
        <Select v-model="status" @update:model-value="filter">
          <SelectTrigger class="h-9 w-[124px] text-[13px]" :aria-label="t('action.status')"
            ><SelectValue
          /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
            <SelectItem value="scheduled">{{ t('teams.hw.wait') }}</SelectItem>
            <SelectItem value="running">{{ t('teams.hw.open') }}</SelectItem>
            <SelectItem value="closed">{{ t('teams.hw.closed') }}</SelectItem>
          </SelectContent>
        </Select>
        <Select v-model="late" @update:model-value="filter">
          <SelectTrigger class="h-9 w-[148px] text-[13px]" :aria-label="t('teams.hw.late')"
            ><SelectValue
          /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('admin.homeworks.allLate') }}</SelectItem>
            <SelectItem value="yes">{{ t('teams.hw.allow') }}</SelectItem>
            <SelectItem value="no">{{ t('teams.hw.noLate') }}</SelectItem>
          </SelectContent>
        </Select>
        <template #actions>
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
        </template>
      </SearchFilterBar>
    </template>
    <PaginatedTable
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      :row-click="open"
      :page="page"
      :page-size="pageSize"
      :page-sizes="sizes"
      show-size-picker
      min-width="980px"
      :empty-text="t('common.noData')"
      @update:page="onPage"
      @update:page-size="onSize"
    >
      <template v-if="failure" #empty><ErrorState :message="failure" @retry="load" /></template>
      <template #pager-left>{{ t('teams.hw.totalCount', { count: total }) }}</template>
    </PaginatedTable>
    <AdminHomeworkSettingsDialog
      v-if="editing"
      :row="editing"
      @close="editing = null"
      @saved="load"
    />
  </WorkbenchShell>
</template>
