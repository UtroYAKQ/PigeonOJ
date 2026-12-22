<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Eye, Gavel } from '@lucide/vue'

import { adminListReports } from '@/api/admin'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { REPORT_STATUS, REPORT_TYPE } from '@/constants/dict'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import ReportHandleDialog from './report-components/ReportHandleDialog.vue'
import type { Report, ReportStatus } from '@/types'

const { t } = useI18n()
const router = useRouter()

const loading = ref(false)
const list = ref<Report[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const query = reactive({ status: 'all' as ReportStatus | 'all' })

const statusTabs = computed(() => [
  { value: 'all', label: t('common.allStatus') },
  ...(Object.keys(REPORT_STATUS) as ReportStatus[]).map((value) => ({
    value,
    label: REPORT_STATUS[value].label,
  })),
])

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await adminListReports({
      page: page.value,
      page_size: pageSize.value,
      status: query.status === 'all' ? undefined : query.status,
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
      key: 'status',
      get: () => query.status,
      set: (value: ReportStatus | 'all') => {
        query.status = value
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

function onStatusChange(value: string | number): void {
  query.status = String(value) as ReportStatus | 'all'
  onSearch()
}

const handleOpen = ref(false)
const handleTarget = ref<Report | null>(null)

function openHandle(report: Report): void {
  handleTarget.value = report
  handleOpen.value = true
}

function openDetail(report: Report): void {
  void router.push(`/admin/reports/${report.id}/content`)
}

function openTarget(report: Report): void {
  void router.push(`/admin/reports/${report.id}/content`)
}


function targetText(report: Report): string {
  return report.target_summary ?? `#${report.target_id.slice(0, 8)}`
}

const columns = computed<AppTableColumn<Report>[]>(() => [
  {
    key: 'target_type',
    title: t('admin.reports.source'),
    width: '90px',
    cell: (row) => {
      const tone =
        row.target_type === 'comment' ? 'info' : row.target_type === 'post' ? 'warning' : 'primary'
      return h(ToneBadge, { tone, label: REPORT_TYPE[row.target_type] ?? row.target_type })
    },
  },
  {
    key: 'target',
    minWidth: 192,
    title: t('admin.reports.target'),
    cell: (row) =>
      h('div', { class: 'min-w-0 space-y-0.5' }, [
        h(OverflowText, { text: targetText(row), class: 'text-[13px]' }),
        h(OverflowText, { text: row.target_id, class: 'font-mono text-[11px] text-muted-foreground' }),
      ]),
  },
  {
    key: 'reporter_nickname',
    cell: (row) => h(UserProfileLink, { userId: row.reporter_id, nickname: row.reporter_nickname }),
    title: t('admin.reports.reporter'),
    width: '130px',
  },
  {
    key: 'reason',
    minWidth: 238,
    title: t('admin.reports.reason'),
    cell: (row) =>
      h(OverflowText, { text: row.reason, lines: 2, class: 'text-[12.5px]' }),
  },
  {
    key: 'status',
    title: t('admin.reports.status'),
    width: '100px',
    cell: (row) => {
      const meta = REPORT_STATUS[row.status]
      return h(ToneBadge, { tone: meta?.tag ?? 'info', label: meta?.label ?? row.status })
    },
  },
  {
    key: 'created_at',
    title: t('admin.reports.createdAt'),
    width: '150px',
    cell: (row) => formatDateTime(row.created_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'handled_at',
    title: t('admin.reports.handledAt'),
    width: '150px',
    cell: (row) => formatDateTime(row.handled_at),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'actions',
    width: '88px',
    title: t('action.handle'),
    align: 'right',
    cell: (row) =>
      h('div', { class: 'flex justify-end gap-1' }, [
        h(IconActionButton, {
          icon: Eye,
          label: t('admin.reports.viewTarget'),
          onClick: () => openTarget(row),
        }),
        row.status === 'pending'
          ? h(IconActionButton, {
              icon: Gavel,
              label: t('action.handle'),
              onClick: () => openHandle(row),
            })
          : null,
      ]),
  },
])

onMounted(load)
</script>

<template>
  <WorkbenchShell :title="t('nav.reports')">
    <template #toolbar>
      <SearchFilterBar :show-search="false">
        <Select
          :model-value="query.status"
          @update:model-value="(value) => (typeof value === 'string' ? onStatusChange(value) : undefined)"
        >
          <SelectTrigger class="h-9 w-[140px] text-[13px]">
            <SelectValue :placeholder="t('common.allStatus')" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem v-for="tab in statusTabs" :key="tab.value" :value="tab.value">
              {{ tab.label }}
            </SelectItem>
          </SelectContent>
        </Select>
        <template #actions>
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load()" />
        </template>
      </SearchFilterBar>
    </template>

    <PaginatedTable
      :columns="columns"
      :data="list"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[10, 20, 50]"
      show-size-picker
      :empty-text="t('admin.reports.empty')"
      :row-click="openDetail"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    />

    <ReportHandleDialog v-model:open="handleOpen" :report="handleTarget" @done="load" />
  </WorkbenchShell>
</template>
