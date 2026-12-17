<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { adminListHomeworks, type AdminHomeworkSummary, type HomeworkStatus } from '@/api/adminHomeworks'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import HomeworkTeamFilter from './homework-components/HomeworkTeamFilter.vue'

const { t } = useI18n()
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } = usePagination()
const rows = ref<AdminHomeworkSummary[]>([])
const loading = ref(false)
const keyword = ref('')
const teamId = ref('')
const status = ref<HomeworkStatus | 'all'>('all')
const statuses = ['upcoming', 'active', 'ended'] as const

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await adminListHomeworks({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
      team_id: teamId.value || undefined,
      status: status.value !== 'all' ? status.value : undefined,
    })
    if (!isCurrent(seq)) return
    rows.value = result.items
    total.value = result.total
  } catch (error) {
    if (!isCurrent(seq)) return
    rows.value = []
    total.value = 0
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

const { sync } = useListQuery([
  { key: 'page', ref: page, type: 'number', defaultValue: 1 },
  {
    key: 'page_size', ref: pageSize, defaultValue: 20,
    parse: (input) => [10, 20, 50, 100].includes(Number(input)) ? Number(input) : 20,
  },
  { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
  {
    key: 'team_id', ref: teamId, defaultValue: '',
    parse: (raw) => raw && /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(raw) ? raw : '',
  },
  {
    key: 'status', ref: status, defaultValue: 'all',
    parse: (raw) => statuses.includes(raw as HomeworkStatus) ? raw as HomeworkStatus : 'all',
  },
], { onChange: () => { void load() } })

onMounted(load)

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

function onSizeChange(value: number): void {
  changeSize(value)
  sync()
  void load()
}

const columns = computed<AppTableColumn<AdminHomeworkSummary>[]>(() => [
  {
    key: 'title', title: t('adminHomework.title'),
    cell: (row) => h(RouterLink, {
      to: { name: 'admin-homework-detail', params: { id: row.id } },
      class: 'block truncate font-medium hover:underline',
      title: row.title,
    }, () => row.title),
  },
  { key: 'team_name', title: t('adminHomework.team'), width: '150px', cellClass: 'truncate' },
  {
    key: 'status', title: t('adminHomework.status'), width: '110px',
    cell: (row) => h(ToneBadge, {
      tone: row.status === 'active' ? 'success' : row.status === 'upcoming' ? 'info' : 'default',
      label: t(`adminHomework.${row.status}`),
    }),
  },
  {
    key: 'due_at', title: t('adminHomework.dueAt'), width: '160px',
    cell: (row) => formatDateTime(row.due_at),
  },
  {
    key: 'allow_late', title: t('adminHomework.late'), width: '175px',
    cell: (row) => t(row.allow_late ? 'adminHomework.allowLate' : 'adminHomework.disallowLate'),
  },
  { key: 'assigned_count', title: t('adminHomework.assigned'), width: '95px', align: 'right' },
  { key: 'submitted_count', title: t('adminHomework.submitted'), width: '95px', align: 'right' },
  { key: 'completed_count', title: t('adminHomework.completed'), width: '95px', align: 'right' },
])
</script>

<template>
  <WorkbenchShell :title="t('nav.homeworksManage')" :description="t('adminHomework.description')">
    <template #toolbar>
      <SearchFilterBar
        v-model:keyword="keyword" :placeholder="t('adminHomework.search')"
        @search="onSearch" @reset="onSearch"
      >
        <HomeworkTeamFilter v-model="teamId" @update:model-value="onSearch" />
        <Select v-model="status" @update:model-value="onSearch">
          <SelectTrigger class="h-9 w-auto min-w-[116px] text-[13px]" :aria-label="t('adminHomework.status')">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{{ t('adminHomework.allStatuses') }}</SelectItem>
            <SelectItem v-for="value in statuses" :key="value" :value="value">
              {{ t(`adminHomework.${value}`) }}
            </SelectItem>
          </SelectContent>
        </Select>
        <template #actions><RefreshButton :loading="loading" @click="load" /></template>
      </SearchFilterBar>
    </template>
    <PaginatedTable
      :columns="columns" :data="rows" :loading="loading" :total="total"
      :page="page" :page-size="pageSize" :page-sizes="[10, 20, 50, 100]"
      :row-key="(row) => row.id" :empty-text="t('adminHomework.noHomeworks')"
      @update:page="onPageChange" @update:page-size="onSizeChange"
    />
  </WorkbenchShell>
</template>
