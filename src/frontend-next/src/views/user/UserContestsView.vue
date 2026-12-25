<script setup lang="ts">
/** 参加的比赛（/user/contests）：独立 tab，复用比赛列表卡片与搜索分页。 */
import { LockKeyhole } from '@lucide/vue'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { virtualHistory, type Attempt, type VirtualHistoryItem } from '@/api/virtual'
import { listMyContests } from '@/api/contests'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ContestCard from '@/components/contests/ContestCard.vue'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import { formatDateTimeRange } from '@/utils/format'
import type { ContestSummary, MyContestItem } from '@/types'

type ContestWithTeam = ContestSummary & { team_id?: string | null }

const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const rows = ref<MyContestItem[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const mode = ref('official')
const attempts = ref<VirtualHistoryItem[]>([])
function openAttempt(item: Attempt) {
  const base = item.team_id ? '/user/contests/team/' + item.team_id : '/user/contests/public'
  void router.push({ path: base + '/' + item.contest_id, query: { virtual: item.id } })
}
const keyword = ref('')

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
    if (mode.value === 'virtual') {
      const response = await virtualHistory({
        page: page.value,
        size: pageSize.value,
        keyword: keyword.value,
      })
      if (!isCurrent(seq)) return
      attempts.value = response.items
      total.value = response.total
      return
    }
    const result = await listMyContests({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value || undefined,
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

const { sync } = useListQuery(
  [
    { key: 'mode', ref: mode, type: 'string', defaultValue: 'official' },
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
  ],
  { onChange: () => void load() },
)

function onModeChange(value: unknown): void {
  mode.value = value === 'virtual' ? 'virtual' : 'official'
  onSearch()
}

function onSearch(): void {
  resetPage()
  sync()
  void load()
}

function onPageChange(value: number): void {
  if (value === page.value) return
  changePage(value)
  sync()
  void load()
}

function onPageSizeChange(value: number): void {
  if (value === pageSize.value) return
  changeSize(value)
  sync()
  void load()
}

/** 团队赛回到团队上下文，公开赛走比赛中心上下文 */
function openContest(item: ContestWithTeam): void {
  const teamId = item.team_id
  const path =
    item.contest_type === 'team' && teamId
      ? `/user/contests/team/${teamId}/${item.id}`
      : `/user/contests/public/${item.id}`
  void router.push(path)
}

onMounted(load)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <SearchFilterBar
      :keyword="keyword"
      :placeholder="t('userHome.searchContest')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <Select :model-value="mode" @update:model-value="onModeChange">
        <SelectTrigger :aria-label="t('userHome.contestMode')" class="h-9 w-[150px] text-[13px]"><SelectValue /></SelectTrigger>
        <SelectContent>
          <SelectItem value="official">{{ t('userHome.officialContestMode') }}</SelectItem>
          <SelectItem value="virtual">{{ t('userHome.virtualContestMode') }}</SelectItem>
        </SelectContent>
      </Select>
    </SearchFilterBar>

    <PaginatedCardGrid
      :items="mode === 'virtual' ? attempts : rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t('userHome.contestsEmpty')"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #default="{ item }">
        <article
          v-if="item.locked"
          class="rounded-lg border bg-muted/40 p-4 text-sm text-muted-foreground"
          :title="t('wrongBook.lockedHint')"
        >
          <div class="flex items-center gap-2">
            <LockKeyhole class="size-4 shrink-0" />
            <strong class="truncate">{{ item.title }}</strong>
          </div>
          <p class="mt-3 text-xs">{{ formatDateTimeRange(item.start_time, item.end_time) }}</p>
          <p class="mt-2 text-xs">{{ t('wrongBook.lockedHint') }}</p>
        </article>
        <ContestCard v-else-if="mode === 'virtual'" :contest="item" @open="openAttempt" />
        <ContestCard v-else :contest="item" @open="openContest" />
      </template>
      <template #pager-left>
        <span class="tabular-nums">{{ t('userHome.contestsTotal', { count: total }) }}</span>
      </template>
    </PaginatedCardGrid>
  </div>
</template>
