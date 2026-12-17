<script setup lang="ts">
import { computed, h, onMounted, ref } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { RouterLink } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { adminListHomeworks, type AdminHomeworkSummary, type HomeworkStatus } from '@/api/adminHomeworks'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { Card } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import HomeworkCompletion from './homework-components/HomeworkCompletion.vue'
import HomeworkReportLink from './homework-components/HomeworkReportLink.vue'
import HomeworkTeamFilter from './homework-components/HomeworkTeamFilter.vue'

const { t } = useI18n()
const wide = useMediaQuery('(min-width: 1024px)')
const pageSizes = [10, 20, 50, 100]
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
    parse: (input) => pageSizes.includes(Number(input)) ? Number(input) : 20,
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

function statusTone(status: HomeworkStatus): 'success' | 'info' | 'default' {
  return status === 'active' ? 'success' : status === 'upcoming' ? 'info' : 'default'
}

function overviewLink(row: AdminHomeworkSummary) {
  return { name: 'admin-homework-detail', params: { id: row.id } }
}

const columns = computed<AppTableColumn<AdminHomeworkSummary>[]>(() => [
  {
    key: 'title', title: t('adminHomework.title'),
    cell: (row) => h('div', { class: 'min-w-0 space-y-1' }, [
      h(RouterLink, {
        to: overviewLink(row),
        class: 'block truncate font-medium text-foreground hover:underline',
        title: row.title,
      }, () => row.title),
      h('p', { class: 'truncate text-xs text-muted-foreground', title: row.team_name }, row.team_name),
    ]),
  },
  {
    key: 'status', title: t('adminHomework.status'), width: '88px',
    cell: (row) => h(ToneBadge, { tone: statusTone(row.status), label: t(`adminHomework.${row.status}`) }),
  },
  {
    key: 'due_at', title: t('adminHomework.dueAt'), width: '146px',
    cell: (row) => h('div', { class: 'space-y-1' }, [
      h('time', { class: 'block text-[12.5px] tabular-nums', datetime: row.due_at }, formatDateTime(row.due_at)),
      h('p', { class: 'text-xs text-muted-foreground' },
        t(row.allow_late ? 'adminHomework.allowLate' : 'adminHomework.disallowLate')),
    ]),
  },
  {
    key: 'completion', title: t('adminHomework.progress'), width: '190px',
    cell: (row) => h(HomeworkCompletion, {
      assigned: row.assigned_count, submitted: row.submitted_count, completed: row.completed_count,
    }),
  },
  {
    key: 'actions', width: '124px', align: 'right', cellClass: 'px-2 text-clip',
    cell: (row) => h(HomeworkReportLink, { id: row.id, title: row.title }),
  },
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
      v-if="wide"
      :columns="columns" :data="rows" :loading="loading" :total="total"
      :page="page" :page-size="pageSize" :page-sizes="pageSizes"
      :row-key="(row) => row.id" :empty-text="t('adminHomework.noHomeworks')"
      @update:page="onPageChange" @update:page-size="onSizeChange"
    />
    <PaginatedCardGrid
      v-else
      :items="rows" :loading="loading" :total="total"
      :page="page" :page-size="pageSize" :page-sizes="pageSizes"
      :empty-text="t('adminHomework.noHomeworks')"
      @update:page="onPageChange" @update:page-size="onSizeChange"
    >
      <template #default="{ item: row }">
        <Card class="flex min-w-0 flex-col gap-3 p-3">
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0 space-y-1">
              <RouterLink
                :to="overviewLink(row)"
                class="block break-words text-sm font-medium hover:underline"
              >
                {{ row.title }}
              </RouterLink>
              <p class="break-words text-xs text-muted-foreground">{{ row.team_name }}</p>
            </div>
            <ToneBadge class="shrink-0" :tone="statusTone(row.status)" :label="t(`adminHomework.${row.status}`)" />
          </div>

          <div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
            <div class="flex flex-wrap items-baseline gap-x-1.5">
              <span>{{ t('adminHomework.dueAt') }}</span>
              <time :datetime="row.due_at" class="text-foreground tabular-nums">{{ formatDateTime(row.due_at) }}</time>
            </div>
            <span>{{ t(row.allow_late ? 'adminHomework.allowLate' : 'adminHomework.disallowLate') }}</span>
          </div>

          <HomeworkCompletion
            :assigned="row.assigned_count" :submitted="row.submitted_count" :completed="row.completed_count"
          />

          <div class="mt-auto flex justify-end border-t border-border pt-2">
            <HomeworkReportLink :id="row.id" :title="row.title" />
          </div>
        </Card>
      </template>
    </PaginatedCardGrid>
  </WorkbenchShell>
</template>
