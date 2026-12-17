<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Plus } from '@lucide/vue'

import { homeworkApi, type Homework } from '@/api/homework'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import HomeworkStatusBadge from '@/components/teams/HomeworkStatusBadge.vue'
import { Button } from '@/components/ui/button'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import HomeworkCreateDialog from './HomeworkCreateDialog.vue'

const props = defineProps<{ teamId: string; isAdmin: boolean }>()

const router = useRouter()
const { t } = useI18n()

const api = homeworkApi(props.teamId)
const rows = ref<Homework[]>([])
const loading = ref(false)
const keyword = ref('')
const createOpen = ref(false)
const now = ref(Date.now())
const { page, pageSize, total, changePage, resetPage, beginLoad, isCurrent } = usePagination()

let clockTimer: number | null = null

const columns = computed<AppTableColumn<Homework>[]>(() => [
  {
    key: 'title',
    title: t('teams.hw.name'),
    cell: (row) => h('span', { class: 'font-medium text-[13.5px]' }, row.title),
  },
  {
    key: 'starts_at',
    title: t('teams.hw.start'),
    width: '170px',
    cell: (row) => formatDateTime(row.starts_at),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'due_at',
    title: t('teams.hw.due'),
    width: '170px',
    cell: (row) => formatDateTime(row.due_at),
    cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
  },
  {
    key: 'late',
    title: t('teams.hw.late'),
    width: '90px',
    cell: (row) => t(row.allow_late ? 'teams.hw.allowed' : 'teams.hw.notAllowed'),
    cellClass: 'text-[12.5px] text-muted-foreground',
  },
  {
    key: 'status',
    title: t('problems.detail.status'),
    width: '112px',
    cell: (row) =>
      h(HomeworkStatusBadge, {
        startsAt: row.starts_at,
        dueAt: row.due_at,
        now: now.value,
      }),
  },
])

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    const result = await api.list({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
    })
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

function onSearch(): void {
  resetPage()
  void load()
}

function onPageChange(value: number): void {
  changePage(value)
  void load()
}

function open(row: Homework): void {
  void router.push(`/teams/${props.teamId}/homeworks/${row.id}`)
}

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
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <SearchFilterBar
      :keyword="keyword"
      :placeholder="t('teams.hw.search')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <template #actions>
        <Button v-if="isAdmin" size="toolbar" @click="createOpen = true">
          <Plus class="size-4" />
          {{ t('teams.hw.create') }}
        </Button>
        <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
      </template>
    </SearchFilterBar>

    <PaginatedTable
      :columns="columns"
      :data="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t('teams.hw.empty')"
      :row-click="open"
      @update:page="onPageChange"
    >
      <template #pager-left>
        <span class="tabular-nums">{{ t('teams.hw.totalCount', { count: total }) }}</span>
      </template>
    </PaginatedTable>

    <HomeworkCreateDialog
      v-if="isAdmin"
      v-model:open="createOpen"
      :team-id="teamId"
      @created="open"
    />
  </div>
</template>
