<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'

import { listContestProblems } from '@/api/contests'
import { listTeamContestProblems } from '@/api/teams'
import ColumnLineList from '@/components/common/ColumnLineList.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import { renderSolveMark } from '@/utils/solveMark'
import type { ContestDetail, ContestProblemItem } from '@/types'

const props = withDefaults(
  defineProps<{
    detail: ContestDetail
    problemHref: (problemId: string) => string | undefined
    /** 团队比赛上下文；非空时统计走团队端点 */
    teamId?: string | null
    /** 题目 tab 是否处于激活态：仅激活时轮询统计 */
    virtual?: boolean
    active?: boolean
  }>(),
  { teamId: null, active: false },
)

const { t } = useI18n()

const POLL_INTERVAL_MS = 30_000

const isIoi = computed(() => props.detail.rule_type === 'IOI')
const rows = ref<ContestProblemItem[]>(props.detail.problems ?? [])
let pollTimer: number | null = null
let statsBusy = false
let disposed = false


watch(
  () => props.detail.problems,
  (value) => {
    rows.value = value ?? []
  },
)

/** 赛中逐题统计随提交变化；详情只在时间边界刷新，故题目 tab 单独轮询 */
async function refreshStats(): Promise<void> {
  if (document.hidden || statsBusy || disposed) return
  statsBusy = true
  const contestId = props.detail.id
  const teamId = props.teamId
  try {
    const latest = teamId
      ? await listTeamContestProblems(teamId, contestId)
      : await listContestProblems(contestId)
    if (!disposed && contestId === props.detail.id && teamId === props.teamId) rows.value = latest
  } catch {
    // 静默失败：保留上次统计，不打断做题
  } finally {
    statsBusy = false
  }
}

function shouldPoll(): boolean {
  if (document.hidden || props.virtual || !props.active || !props.detail.can_view_problems) return false
  if (props.detail.status !== 'running') return false
  // 封榜期普通用户读到的统计已按封榜边界截断，不再轮询；管理角色仍看实时值
  return props.detail.can_manage || !props.detail.board_frozen
}

function stopPolling(): void {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer)
    pollTimer = null
  }
}

function syncPolling(): void {
  if (!shouldPoll()) {
    stopPolling()
    return
  }
  if (pollTimer === null) {
    pollTimer = window.setInterval(() => void refreshStats(), POLL_INTERVAL_MS)
  }
}

watch(
  () => props.active,
  (active) => {
    // 进入题目 tab 立即拉一次最新统计，之后由定时器续更
    if (!props.virtual && active && props.detail.can_view_problems) void refreshStats()
    syncPolling()
  },
  { immediate: true },
)

watch(
  () => [props.detail.can_view_problems, props.detail.status, props.detail.board_frozen],
  syncPolling,
)

function onVisibilityChange(): void {
  if (!document.hidden && !props.virtual && props.active && props.detail.can_view_problems) {
    void refreshStats()
  }
  syncPolling()
}
onMounted(() => document.addEventListener('visibilitychange', onVisibilityChange))
onBeforeUnmount(() => {
  disposed = true
  stopPolling()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})

const columns = computed<AppTableColumn<any>[]>(() => {
  const cols: AppTableColumn<any>[] = [
    {
      key: 'solved',
      title: '',
      width: '52px',
      cell: (row) => renderSolveMark(t, row.solved),
    },
    {
      key: 'letter',
      width: '56px',
      title: t('contests.detail.letter'),
      cell: (row) => String(row.letter ?? '--'),
      cellClass: 'text-[12.5px] font-medium tabular-nums text-muted-foreground',
    },
    {
      key: 'title',
      minWidth: 240,
      title: t('problems.list.name'),
      cell: (row) => String(row.title),
      cellClass: 'font-medium',
    },
    {
      key: 'stats',
      width: '108px',
      title: t('contests.detail.stats'),
      align: 'center',
      cell: (row) => `${row.accepted_count ?? 0}/${row.submission_count ?? 0}`,
      cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
    },
  ]
  if (isIoi.value) {
    cols.push({
      key: 'score',
      width: '68px',
      title: t('contests.list.problemScore'),
      cell: (row) => (row.score > 0 ? String(row.score) : '--'),
      cellClass: 'text-[12.5px] tabular-nums text-muted-foreground',
    })
  }
  return cols
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2">
    <InlineNotice v-if="!detail.can_view_problems">
      {{ t('contests.detail.notVisible') }}
    </InlineNotice>

    <ColumnLineList
      v-else
      :columns="columns"
      :items="rows"
      :row-href="(row: ContestProblemItem) => problemHref(row.problem_id)"
      :empty-text="t('contests.list.problemsEmpty')"
    />
  </div>
</template>