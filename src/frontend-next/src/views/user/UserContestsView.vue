<script setup lang="ts">
/** 参加的比赛（/user/contests）：独立 tab，复用比赛列表卡片与搜索分页。 */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { listMyContests } from '@/api/contests'
import PaginatedCardGrid from '@/components/common/PaginatedCardGrid.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import ContestCard from '@/components/contests/ContestCard.vue'
import { useListQuery } from '@/composables/useListQuery'
import { usePagination } from '@/composables/usePagination'
import { message } from '@/utils/feedback'
import type { ContestSummary, MyContestItem } from '@/types'

type ContestWithTeam = ContestSummary & { team_id?: string | null }

const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const rows = ref<MyContestItem[]>([])
const { page, pageSize, total, changePage, changeSize, resetPage, beginLoad, isCurrent } =
  usePagination()

const keyword = ref('')

async function load(): Promise<void> {
  const seq = beginLoad()
  loading.value = true
  try {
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
    { key: 'page', ref: page, type: 'number', defaultValue: 1 },
    { key: 'page_size', ref: pageSize, type: 'number', defaultValue: 20 },
    { key: 'keyword', ref: keyword, type: 'string', defaultValue: '' },
  ],
  { onChange: () => void load() },
)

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
      fill
      :keyword="keyword"
      :placeholder="t('userHome.searchContest')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    />

    <PaginatedCardGrid
      :items="rows"
      :loading="loading"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :empty-text="t('userHome.contestsEmpty')"
      @update:page="onPageChange"
      @update:page-size="onPageSizeChange"
    >
      <template #default="{ item }">
        <ContestCard :contest="item" @open="openContest" />
      </template>
      <template #pager-left>
        <span class="tabular-nums">{{ t('userHome.contestsTotal', { count: total }) }}</span>
      </template>
    </PaginatedCardGrid>
  </div>
</template>