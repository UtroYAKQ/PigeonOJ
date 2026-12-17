<script setup lang="ts">
import { computed, h, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { adminVirtualSessions, type AdminVirtualSummary } from '@/api/virtual'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import OverflowText from '@/components/common/OverflowText.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { TooltipHint } from '@/components/ui/tooltip'
import ErrorState from '@/components/common/ErrorState.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { formatDateTime } from '@/utils/format'
import type { ContestStatusType } from '@/types'
import { useAdminPagedList } from './useAdminPagedList'

const { t } = useI18n()
const router = useRouter()
const status = ref<ContestStatusType | 'all'>('all')
const type = ref<'public' | 'team' | 'all'>('all')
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
      parse: (v) => (v === 'scheduled' || v === 'running' || v === 'finished' ? v : 'all'),
    },
    {
      key: 'type',
      ref: type,
      defaultValue: 'all',
      parse: (v) => (v === 'team' || v === 'public' ? v : 'all'),
    },
  ],
  (args) =>
    adminVirtualSessions({
      ...args,
      status: status.value === 'all' ? undefined : status.value,
      contest_type: type.value === 'all' ? undefined : type.value,
    }),
)

function open(session: AdminVirtualSummary): void {
  void router.push(`/admin/virtual-sessions/${session.id}`)
}

const columns = computed<AppTableColumn<AdminVirtualSummary>[]>(() => [
  {
    key: 'title',
    title: t('contests.list.titleLabel'),
    cell: (row) =>
      h('div', { class: 'flex min-w-[220px] items-center gap-2.5' }, [
        h(BaseAvatar, {
          kind: 'contest',
          src: row.logo,
          name: row.title,
          size: 28,
          round: false,
          radius: 6,
          bordered: true,
        }),
        h(OverflowText, { class: 'text-[13.5px] font-medium', text: row.title }),
      ]),
  },
  {
    key: 'contest_type',
    title: t('contests.list.type'),
    width: '116px',
    cell: (row) =>
      h('div', { class: 'min-w-0' }, [
        h(ToneBadge, {
          tone: row.team_id ? 'warning' : 'info',
          label: t(row.team_id ? 'contests.list.typeTeam' : 'contests.list.typePublic'),
        }),
        row.team_name
          ? h(OverflowText, { class: 'text-xs text-muted-foreground', text: row.team_name })
          : null,
      ]),
  },
  {
    key: 'id',
    title: t('admin.virtual.session'),
    width: '104px',
    cell: (row) => h(TooltipHint, { text: row.id }, {
      default: () => h('span', { class: 'rounded-sm font-mono focus-visible:ring-2 focus-visible:ring-ring', tabindex: 0 }, row.id.slice(0, 8)),
    }),
    cellClass: 'font-mono text-muted-foreground',
  },
  { key: 'creator_nickname', title: t('admin.teams.creator'), width: '11%' },
  {
    key: 'rule_type',
    title: t('contests.list.ruleType'),
    width: '68px',
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'participant_count',
    title: t('admin.virtual.count'),
    width: '84px',
    align: 'center',
    cellClass: 'tabular-nums',
  },
  {
    key: 'submission_count',
    title: t('admin.virtual.attempts'),
    width: '76px',
    align: 'center',
    cellClass: 'tabular-nums',
  },
  {
    key: 'start_time',
    title: t('contests.list.startTime'),
    width: '148px',
    cell: (row) => formatDateTime(row.start_time),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'end_time',
    title: t('contests.list.endTime'),
    width: '148px',
    cell: (row) => formatDateTime(row.finished_at || row.end_time),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'status',
    title: t('action.status'),
    width: '106px',
    cell: (row) => h(ContestStatusBadge, { status: row.status }),
  },
])
</script>

<template>
  <WorkbenchShell :title="t('nav.virtualManage')">
    <template #toolbar>
      <SearchFilterBar
        v-model:keyword="draft"
        :placeholder="t('admin.virtual.search')"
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
            <SelectItem value="scheduled">{{ t('contests.statusScheduled') }}</SelectItem>
            <SelectItem value="running">{{ t('contests.statusRunning') }}</SelectItem>
            <SelectItem value="finished">{{ t('contests.statusFinished') }}</SelectItem>
          </SelectContent>
        </Select>
        <Select v-model="type" @update:model-value="filter">
          <SelectTrigger class="h-9 w-[124px] text-[13px]" :aria-label="t('contests.list.type')"
            ><SelectValue
          /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('contests.list.typeAll') }}</SelectItem>
            <SelectItem value="public">{{ t('contests.list.typePublic') }}</SelectItem>
            <SelectItem value="team">{{ t('contests.list.typeTeam') }}</SelectItem>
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
      min-width="1220px"
      :empty-text="t('common.noData')"
      @update:page="onPage"
      @update:page-size="onSize"
    >
      <template v-if="failure" #empty><ErrorState :message="failure" @retry="load" /></template>
      <template #pager-left>{{ t('admin.virtual.total', { count: total }) }}</template>
    </PaginatedTable>
  </WorkbenchShell>
</template>
