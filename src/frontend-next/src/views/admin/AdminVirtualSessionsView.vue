<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Eye, Search } from '@lucide/vue'

import {
  adminGetVirtualSession,
  adminListVirtualSessions,
  type AdminVirtualSessionDetail,
  type AdminVirtualSessionItem,
  type AdminVirtualSessionQuery,
} from '@/api/admin'
import IconActionButton from '@/components/common/IconActionButton.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'

const { t } = useI18n()
const emptyFilters = () => ({
  title: '',
  team: '',
  creator: '',
  source: 'all' as 'all' | NonNullable<AdminVirtualSessionQuery['source']>,
  status: 'all' as 'all' | NonNullable<AdminVirtualSessionQuery['status']>,
})
const filters = reactive(emptyFilters())
let applied: AdminVirtualSessionQuery = {}
const loading = ref(false)
const rows = ref<AdminVirtualSessionItem[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await adminListVirtualSessions({
      ...applied,
      page: page.value,
      page_size: pageSize.value,
    })
    if (isCurrent(seq)) {
      rows.value = result.items
      total.value = result.total
    }
  } catch (error) {
    if (isCurrent(seq))
      message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (isCurrent(seq)) loading.value = false
  }
}

function applyFilters(): void {
  applied = {
    title: filters.title.trim() || undefined,
    team: filters.team.trim() || undefined,
    creator: filters.creator.trim() || undefined,
    source: filters.source === 'all' ? undefined : filters.source,
    status: filters.status === 'all' ? undefined : filters.status,
  }
  resetPage()
  void load()
}

function clearFilters(): void {
  Object.assign(filters, emptyFilters())
  applyFilters()
}

function openPage(value: number): void {
  changePage(value)
  void load()
}

function resizePage(value: number): void {
  changeSize(value)
  void load()
}

const detailOpen = ref(false)
const detailLoading = ref(false)
const detailData = ref<AdminVirtualSessionDetail>()
const detailError = ref('')
let detailSeq = 0

async function openDetail(row: AdminVirtualSessionItem): Promise<void> {
  const seq = ++detailSeq
  detailData.value = undefined
  detailError.value = ''
  detailLoading.value = true
  detailOpen.value = true
  try {
    const result = await adminGetVirtualSession(row.id)
    if (seq === detailSeq) detailData.value = result
  } catch (error) {
    if (seq === detailSeq) {
      detailError.value = error instanceof Error ? error.message : t('common.loadFailed')
    }
  } finally {
    if (seq === detailSeq) detailLoading.value = false
  }
}

function sourceLabel(row: AdminVirtualSessionItem): string {
  return t(row.team_id ? 'contests.list.typeTeam' : 'contests.list.typePublic')
}

const columns = computed<AppTableColumn<AdminVirtualSessionItem>[]>(() => [
  { key: 'contest_title', title: t('admin.virtualSessions.contest'), cellClass: 'font-medium' },
  { key: 'source', title: t('admin.virtualSessions.source'), width: '92px', cell: sourceLabel },
  {
    key: 'team_name',
    title: t('admin.virtualSessions.team'),
    width: '128px',
    cell: (row) => row.team_name ?? '—',
  },
  {
    key: 'creator_nickname',
    title: t('admin.virtualSessions.creator'),
    width: '112px',
    cell: (row) => row.creator_nickname ?? '—',
  },
  {
    key: 'participant_count',
    title: t('admin.virtualSessions.participants'),
    width: '92px',
    align: 'right',
    cellClass: 'tabular-nums',
  },
  {
    key: 'start_time',
    title: t('admin.virtualSessions.start'),
    width: '148px',
    cell: (row) => formatDateTime(row.start_time),
    cellClass: 'text-muted-foreground tabular-nums',
  },
  {
    key: 'end_time',
    title: t('admin.virtualSessions.end'),
    width: '148px',
    cell: (row) => formatDateTime(row.end_time),
    cellClass: 'text-muted-foreground tabular-nums',
  },
  {
    key: 'status',
    title: t('action.status'),
    width: '112px',
    cell: (row) => h(ContestStatusBadge, { status: row.status }),
  },
  {
    key: 'detail',
    width: '52px',
    align: 'right',
    cellClass: 'overflow-visible px-1',
    cell: (row) =>
      h(IconActionButton, {
        icon: Eye,
        label: t('admin.virtualSessions.viewDetail'),
        onClick: () => {
          void openDetail(row)
        },
      }),
  },
])

const detailFields = computed(() => {
  const row = detailData.value
  if (!row) return []
  return [
    { key: 'source', label: t('admin.virtualSessions.source'), value: sourceLabel(row) },
    { key: 'team', label: t('admin.virtualSessions.team'), value: row.team_name ?? '—' },
    {
      key: 'creator',
      label: t('admin.virtualSessions.creator'),
      value: row.creator_nickname ?? '—',
    },
    {
      key: 'participants',
      label: t('admin.virtualSessions.participants'),
      value: row.participant_count,
    },
    {
      key: 'start',
      label: t('admin.virtualSessions.start'),
      value: formatDateTime(row.start_time),
    },
    { key: 'end', label: t('admin.virtualSessions.end'), value: formatDateTime(row.end_time) },
    {
      key: 'created',
      label: t('admin.virtualSessions.created'),
      value: formatDateTime(row.created_at),
    },
    ...(row.finished_at
      ? [
          {
            key: 'finished',
            label: t('admin.virtualSessions.finished'),
            value: formatDateTime(row.finished_at),
          },
        ]
      : []),
    {
      key: 'submissions',
      label: t('admin.virtualSessions.submissions'),
      value: row.submission_count,
    },
    { key: 'id', label: t('admin.virtualSessions.id'), value: row.id },
  ]
})

onMounted(() => {
  void load()
})
</script>

<template>
  <WorkbenchShell
    :title="t('nav.virtualSessions')"
    :description="t('admin.virtualSessions.description')"
  >
    <template #toolbar>
      <form
        class="grid grid-cols-2 items-end gap-2 sm:grid-cols-3 xl:grid-cols-[repeat(3,minmax(0,1fr))_minmax(7rem,auto)_minmax(7rem,auto)_auto]"
        @submit.prevent="applyFilters"
      >
        <div class="col-span-2 min-w-0 space-y-1.5 sm:col-span-1">
          <Label for="virtual-session-title">{{ t('admin.virtualSessions.contest') }}</Label>
          <Input
            id="virtual-session-title"
            v-model="filters.title"
            :placeholder="t('admin.virtualSessions.titlePlaceholder')"
            maxlength="128"
          />
        </div>
        <div class="min-w-0 space-y-1.5">
          <Label for="virtual-session-team">{{ t('admin.virtualSessions.team') }}</Label>
          <Input
            id="virtual-session-team"
            v-model="filters.team"
            :placeholder="t('admin.virtualSessions.teamPlaceholder')"
            maxlength="64"
          />
        </div>
        <div class="min-w-0 space-y-1.5">
          <Label for="virtual-session-creator">{{ t('admin.virtualSessions.creator') }}</Label>
          <Input
            id="virtual-session-creator"
            v-model="filters.creator"
            :placeholder="t('admin.virtualSessions.creatorPlaceholder')"
            maxlength="64"
          />
        </div>
        <div class="min-w-0 space-y-1.5">
          <Label for="virtual-session-source">{{ t('admin.virtualSessions.source') }}</Label>
          <Select v-model="filters.source">
            <SelectTrigger id="virtual-session-source" class="w-full"
              ><SelectValue
            /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('admin.virtualSessions.allSources') }}</SelectItem>
              <SelectItem value="public">{{ t('contests.list.typePublic') }}</SelectItem>
              <SelectItem value="team">{{ t('contests.list.typeTeam') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div class="min-w-0 space-y-1.5">
          <Label for="virtual-session-status">{{ t('action.status') }}</Label>
          <Select v-model="filters.status">
            <SelectTrigger id="virtual-session-status" class="w-full"
              ><SelectValue
            /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{{ t('common.allStatus') }}</SelectItem>
              <SelectItem value="scheduled">{{ t('contests.statusScheduled') }}</SelectItem>
              <SelectItem value="running">{{ t('contests.statusRunning') }}</SelectItem>
              <SelectItem value="finished">{{ t('contests.statusFinished') }}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div class="col-span-2 flex flex-wrap items-center gap-1 sm:col-span-1">
          <Button type="submit" size="toolbar">
            <Search class="size-3.5" aria-hidden="true" />
            {{ t('action.search') }}
          </Button>
          <Button type="button" size="toolbar" variant="ghost" @click="clearFilters">{{
            t('action.reset')
          }}</Button>
          <RefreshButton :loading="loading" @click.prevent="load" />
        </div>
      </form>
    </template>

    <PaginatedTable
      min-width="1080px"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :page-sizes="[20, 50, 100]"
      :empty-text="t('admin.virtualSessions.empty')"
      :row-click="openDetail"
      show-size-picker
      @update:page="openPage"
      @update:page-size="resizePage"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('admin.virtualSessions.total', { count: total }) }}</span>
      </template>
    </PaginatedTable>

    <Dialog v-model:open="detailOpen">
      <DialogContent class="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{{ t('admin.virtualSessions.detail') }}</DialogTitle>
          <DialogDescription>{{ t('admin.virtualSessions.description') }}</DialogDescription>
        </DialogHeader>
        <p v-if="detailLoading" role="status" class="text-sm text-muted-foreground">
          {{ t('common.loading') }}
        </p>
        <p v-else-if="detailError" role="alert" class="text-sm text-destructive">
          {{ detailError }}
        </p>
        <template v-else-if="detailData">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="min-w-0 break-all font-semibold">{{ detailData.contest_title }}</h3>
            <ContestStatusBadge :status="detailData.status" />
          </div>
          <dl class="grid grid-cols-2 gap-x-4 gap-y-3 border-t pt-3 text-sm">
            <div
              v-for="field in detailFields"
              :key="field.key"
              :class="{ 'col-span-2': field.key === 'id' }"
            >
              <dt class="text-muted-foreground">{{ field.label }}</dt>
              <dd class="mt-0.5 break-all tabular-nums">{{ field.value }}</dd>
            </div>
          </dl>
        </template>
      </DialogContent>
    </Dialog>
  </WorkbenchShell>
</template>
