<script setup lang="ts">
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { getTeamProblemSetBoard } from '@/api/teams'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import { useScoreboardTracks } from '@/components/common/scoreboard-tracks'
import RefreshButton from '@/components/common/RefreshButton.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { message } from '@/utils/feedback'
import type { TeamSetBoard, TeamSetBoardMember } from '@/types'

const props = defineProps<{
  teamId: string
  setId: string
  active: boolean
}>()

const { t } = useI18n()

const PAGE_SIZE = 20

const board = ref<TeamSetBoard | null>(null)
const tracks = useScoreboardTracks(() => board.value?.problems.length ?? 0)
const loading = ref(false)
const page = ref(1)

const columns = computed<AppTableColumn<TeamSetBoardMember>[]>(() => {
  const problemColumns: AppTableColumn<TeamSetBoardMember>[] = (
    board.value?.problems ?? []
  ).map((problem, index) => ({
    key: `problem-${problem.order}`,
    title: String(problem.order),
    ...tracks.value.scoreOnly,
    cell: (row) => {
      const score = row.scores[index]
      return score == null
        ? h('span', { class: 'text-muted-foreground' }, '-')
        : String(score)
    },
    cellClass: 'tabular-nums',
  }))
  return [
    {
      key: 'rank',
      title: t('problemSets.board.rank'),
      width: tracks.value.rank,
      cell: (row) => String(row.rank),
      cellClass: 'tabular-nums text-muted-foreground',
    },
    {
      key: 'user',
      title: t('problemSets.board.user'),
      ...tracks.value.name,
      headerClass: 'sticky left-0 z-10 bg-surface',
      cell: (row) => h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
      cellClass: 'sticky left-0 z-[1] bg-background font-medium',
    },
    {
      key: 'total_score',
      title: t('problemSets.board.totalScore'),
      width: tracks.value.metric,
      headerClass: 'border-r border-border',
      cell: (row) => String(row.total_score),
      cellClass: 'tabular-nums font-semibold border-r border-border',
    },
    ...problemColumns,
  ]
})

async function load(pageNo = page.value): Promise<void> {
  loading.value = true
  try {
    page.value = pageNo
    board.value = await getTeamProblemSetBoard(props.teamId, props.setId, {
      page: pageNo,
      page_size: PAGE_SIZE,
    })
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

watch(
  [() => props.active, () => props.teamId, () => props.setId],
  () => {
    if (props.active) void load(1)
  },
  { immediate: true },
)
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <div class="flex shrink-0 items-center justify-between gap-2">
      <span class="text-[12.5px] text-muted-foreground">
        {{ t('problemSets.board.totalCount', { count: board?.total ?? 0 }) }}
      </span>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load()" />
    </div>

    <PaginatedTable
      :columns="columns"
      :min-width="board?.problems.length ? undefined : tracks.setMetadataMinWidth"
      :data="board?.rows ?? []"
      :loading="loading"
      :total="board?.total ?? 0"
      :page="page"
      :page-size="PAGE_SIZE"
      :empty-text="t('problemSets.board.empty')"
      @update:page="load"
    />
  </div>
</template>