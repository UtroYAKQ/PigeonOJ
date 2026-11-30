<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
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
    /** 团队比赛上下文；非空时统计走团队端点 */
    teamId?: string | null
    /** 题目 tab 是否处于激活态：仅激活时轮询统计 */
    active?: boolean
  }>(),
  { teamId: null, active: false },
)

const emit = defineEmits<{
  open: [problemId: string]
}>()

const { t } = useI18n()

const POLL_INTERVAL_MS = 30_000

const isIoi = computed(() => props.detail.rule_type === 'IOI')
const rows = ref<ContestProblemItem[]>(props.detail.problems ?? [])
let pollTimer: number | null = null


watch(
  () => props.detail.problems,
  (value) => {
    rows.value = value ?? []
  },
)

function openProblem(row: { problem_id: string }): void {
  emit('open', row.problem_id)
}

/** 赛中逐题统计随提交变化；详情只在时间边界刷新，故题目 tab 单独轮询 */
async function refreshStats(): Promise<void> {
  try {
    rows.value = props.teamId
      ? await listTeamContestProblems(props.teamId, props.detail.id)
      : await listContestProblems(props.detail.id)

  } catch {
    // 静默失败：保留上次统计，不打断做题
  }
}

function shouldPoll(): boolean {
  if (!props.active || !props.detail.can_view_problems) return false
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
    if (active && props.detail.can_view_problems) void refreshStats()
    syncPolling()
  },
  { immediate: true },
)

watch(
  () => [props.detail.can_view_problems, props.detail.status, props.detail.board_frozen],
  syncPolling,
)

onBeforeUnmount(stopPolling)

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
      title: t('contests.detail.letter'),
      width: '64px',
      cell: (row) => String(row.letter ?? '--'),
      cellClass: 'text-[12.5px] font-medium tabular-nums text-muted-foreground',
    },
    {
      key: 'title',
      title: t('problems.list.name'),
      cell: (row) => String(row.title),
      cellClass: 'font-medium',
    },
    {
      key: 'stats',
      title: t('contests.detail.stats'),
      width: '120px',
      align: 'center',
      headerClass: 'text-center',
      cell: (row) => {
        const accepted = row.accepted_count ?? 0
        const submissions = row.submission_count ?? 0
        return `${accepted}/${submissions}`
      },
      cellClass: 'text-center text-[12.5px] tabular-nums text-muted-foreground',
    },
  ]
  if (isIoi.value) {
    cols.push({
      key: 'score',
      title: t('contests.list.problemScore'),
      width: '90px',
      align: 'right',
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
      :row-click="openProblem"
      :empty-text="t('contests.list.problemsEmpty')"
    />
  </div>
</template>