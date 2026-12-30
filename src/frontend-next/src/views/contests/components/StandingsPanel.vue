<script setup lang="ts">
import { submissionScope } from '@/utils/submissionScope'
import OverflowText from '@/components/common/OverflowText.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, h, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { getContestBoard, listContestCellAccepted } from '@/api/contests'
import { getTeamContestBoard, listTeamContestCellAccepted } from '@/api/teams'
import { listUserFollowing } from '@/api/users'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import { useScoreboardTracks } from '@/components/common/scoreboard-tracks'
import RefreshButton from '@/components/common/RefreshButton.vue'
import FilterCheckbox from '@/components/common/FilterCheckbox.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'

import type { AppTableColumn } from '@/components/common/table-types'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import BoardCell from './BoardCell.vue'
import CellSubmissionsDialog from './CellSubmissionsDialog.vue'
import type {
  Board,
  BoardCell as BoardCellData,
  ContestDetail,
  ContestSubmissionItem,
} from '@/types'

const props = withDefaults(
  defineProps<{
    detail: Pick<ContestDetail, 'id' | 'can_manage' | 'can_view_problems' | 'status' | 'rule_type' | 'problems' | 'board_frozen' | 'identifier_prompt' | 'submissions_scope'>
    teamId: string | null
    contextBase: string
    active: boolean
    /** 报名等操作后由父级自增，触发静默重拉榜单 */
    refreshToken: number
    /** 后台真实榜单页：强制 reveal，不依赖 URL query */
    forceReveal?: boolean
    /** 管理页写入期间禁用手动刷新；普通比赛榜单不传。 */
    actionsBusy?: boolean
    /** 后台真实榜不插入「我的成绩」额外行；普通榜默认插入 */
    showMe?: boolean
    virtualBoard?: Board
  }>(),
  {
    showMe: true,
  },
)

const router = useRouter()
const route = useRoute()
const { t } = useI18n()
const userStore = useUserStore()

const BOARD_PAGE_SIZE = 20
/** 进行中榜单轮询间隔：须小于后端读缓存 TTL（当前 20s），让轮询命中缓存 */
const POLL_INTERVAL_MS = 15000

const emit = defineEmits<{ refresh: [] }>()
const originalBoard = ref<Board | null>(null)
const board = computed(() => props.virtualBoard ?? originalBoard.value)
const headerCells = computed<Pick<BoardCellData, 'problem_id' | 'letter' | 'problem_score'>[]>(() => {
  const cells = board.value?.rows[0]?.cells
  if (cells?.length) return cells
  // 未产生排名时没有成绩行，但有看题权限的用户仍可见比赛编排。
  // 赛前必须是管理角色；始终使用服务端已经授权返回的题目，不按题数虚构列。
  const detail = props.detail
  if (!detail.can_view_problems || (detail.status === 'scheduled' && !detail.can_manage)) return []
  return detail.problems.map((problem) => ({
    problem_id: problem.problem_id,
    letter: problem.letter,
    problem_score: problem.score,
  }))
})
const tracks = useScoreboardTracks(() => headerCells.value.length)
const loading = ref(false)
const loaded = ref(false)
const keyword = ref('')
const page = ref(1)
const onlyFollowing = ref(false)
const followingIds = ref<Set<string>>(new Set())
let pollTimer: number | null = null

/** 登录态下拉取自己的关注用户 id 集合（分页取全量），供榜单标记与「只看关注」。
 *  仅前端标注，不写入共享榜单缓存；失败时静默降级为不标记。 */
async function loadFollowing(): Promise<void> {
  const me = userStore.user?.id
  if (!me) {
    followingIds.value = new Set()
    return
  }
  const ids = new Set<string>()
  try {
    for (let current = 1; current <= 50; current += 1) {
      const result = await listUserFollowing(me, { page: current, page_size: 100 })
      if (!result.items.length) break
      for (const item of result.items) ids.add(item.id)
      if (current * 100 >= result.total) break
    }
  } catch {
    // 关注集合拉取失败：不标记关注，榜单照常展示
  }
  followingIds.value = ids
}

function onOnlyFollowingChange(value: boolean): void {
  onlyFollowing.value = value
  page.value = 1
}

watch(() => userStore.user?.id, () => void loadFollowing(), { immediate: true })

const isAcm = computed(() => (board.value?.rule_type ?? props.detail.rule_type) === 'ACM')

/** 管理角色经 `?reveal=1` 查看真实榜；后台真实榜页直接强制 reveal。
 *  后端仍会二次校验权限 */
const reveal = computed(
  () =>
    props.forceReveal === true ||
    (props.detail.can_manage && route.query.reveal === '1'),
)

/** 每题全场首次 AC 的时间戳（一血判定；封榜格不参与，避免提前揭晓） */
const firstAcceptedAt = computed<Record<string, number>>(() => {
  const map: Record<string, number> = {}
  if (!board.value) return map
  for (const row of board.value.rows) {
    for (const cell of row.cells) {
      if (!cell.accepted || !cell.accepted_at || cell.is_frozen) continue
      const ts = Date.parse(cell.accepted_at)
      if (Number.isNaN(ts)) continue
      const current = map[cell.problem_id]
      if (current === undefined || ts < current) map[cell.problem_id] = ts
    }
  }
  return map
})

function isFirstSolve(cell: BoardCellData): boolean {
  if (!cell.accepted || !cell.accepted_at || cell.is_frozen) return false
  const ts = Date.parse(cell.accepted_at)
  if (Number.isNaN(ts)) return false
  const first = firstAcceptedAt.value[cell.problem_id]
  return first !== undefined && ts === first
}

interface BoardRowView {
  rank: number
  user_id: string
  nickname: string
  participant_identifier?: string | null
  solved: number
  metric: number
  cells: BoardCellData[]
}

/** 榜单 AC 格可点：与提交记录同一窗口与角色门控（封榜格子保持冻结态，不可点） */
const canViewSubmissions = computed(() => {
  if (props.virtualBoard) return false
  const detail = props.detail
  if (!userStore.isLoggedIn) return false
  return submissionScope(detail) === 'all'
})

const rows = computed<BoardRowView[]>(() => {
  if (!board.value) return []
  return board.value.rows.map((row) => ({
    rank: row.rank,
    user_id: row.user_id,
    nickname: row.nickname,
    participant_identifier: row.participant_identifier,
    solved: row.solved,
    metric: isAcm.value ? row.total_penalty : row.total_score,
    cells: row.cells,
  }))
})

const showIdentifier = computed(() => !props.virtualBoard && props.detail.identifier_prompt != null)
const filteredRows = computed<BoardRowView[]>(() => {
  const meId = userStore.user?.id
  let list = rows.value
  if (onlyFollowing.value) {
    list = list.filter(
      (row) => row.user_id !== meId && followingIds.value.has(row.user_id),
    )
  }
  const needle = keyword.value.trim().toLowerCase()
  if (!needle) return list
  return list.filter((row) => row.nickname.toLowerCase().includes(needle) || (showIdentifier.value && row.participant_identifier?.toLowerCase().includes(needle)))
})

const pagedRows = computed<BoardRowView[]>(() => {
  const start = (page.value - 1) * BOARD_PAGE_SIZE
  return filteredRows.value.slice(start, start + BOARD_PAGE_SIZE)
})

/** 当前用户自己的榜单行：与共享榜单同源（封榜后即封榜快照，不暴露真实成绩） */
const meRow = computed<BoardRowView | null>(() => {
  const me = board.value?.me
  if (!me) return null
  return {
    rank: me.rank,
    user_id: me.user_id,
    nickname: me.nickname,
    participant_identifier: me.participant_identifier,
    solved: me.solved,
    metric: isAcm.value ? me.total_penalty : me.total_score,
    cells: me.cells,
  }
})

/** 自己的行始终作为额外一行插入表格顶部（即使已在榜中，也保留原榜行，不合并）；
 *  后台真实榜单页传 showMe=false，只展示全量真实榜 */
const displayRows = computed<BoardRowView[]>(() => {
  const me = props.showMe === false ? null : meRow.value
  return me ? [me, ...pagedRows.value] : pagedRows.value
})


const columns = computed<AppTableColumn<BoardRowView>[]>(() => {
  const list: AppTableColumn<BoardRowView>[] = [
    {
      key: 'rank',
      title: t('contests.board.rank'),
      width: tracks.value.rank,
      cell: (row) => String(row.rank),
      cellClass: 'tabular-nums text-muted-foreground',
    },
    {
      key: 'user',
      title: t('contests.board.user'),
      ...(headerCells.value.length ? { width: tracks.value.contestName } : tracks.value.name),
      cell: (row) =>
        h('div', { class: 'flex min-w-0 items-center gap-1.5' }, [
          h(
            UserProfileLink,
            {
              userId: row.user_id,
              nickname: row.nickname,
              class: 'font-medium transition-colors hover:text-primary',
            },
            () => h(OverflowText, { text: row.nickname, focusable: false }),
          ),
          row === meRow.value
            ? h(
                'span',
                { class: 'shrink-0 text-[11px] text-muted-foreground' },
                t('contests.board.meTag'),
              )
            : null,
        ]),
    },
    {
      key: 'solved',
      title: t('contests.board.solved'),
      width: tracks.value.solved,
      align: 'center',
      cell: (row) =>
        h(
          'span',
          { class: 'tabular-nums text-muted-foreground' },
          `${row.solved}/${row.cells.length}`,
        ),
    },
    {
      key: 'metric',
      title: isAcm.value ? t('contests.board.penalty') : t('contests.board.totalScore'),
      width: tracks.value.metric,
      cell: (row) => String(row.metric),
      cellClass: 'tabular-nums font-medium',
    },
  ]
  if (showIdentifier.value) list.splice(2, 0, {
    key: 'participant_identifier',
    title: t('contests.identifier.label'),
    ...tracks.value.identifier,
    cell: row => h(OverflowText, { text: row.participant_identifier || '—' }),
  })
  headerCells.value.forEach((cell, index) => {
    const letter = cell.letter ?? String(index + 1)
    const title =
      !isAcm.value && cell.problem_score > 0 ? `${letter} · ${cell.problem_score}` : letter
    list.push({
      key: `cell-${cell.problem_id}`,
      title,
      ...tracks.value.problem,
      align: 'center',
      cell: (row) => {
        const target = row.cells[index]
        if (!target) return h('span', { class: 'text-muted-foreground/50' }, '·')
        return h(BoardCell, {
          cell: target,
          acm: isAcm.value,
          first: isFirstSolve(target),
          clickable: canViewSubmissions.value,
          onOpen: () => void openCell(row, target),
        })
      },
    })
  })
  return list
})

const cellModal = reactive({
  open: false,
  loading: false,
  letter: '',
  member: null as BoardRowView | null,
  items: [] as ContestSubmissionItem[],
})

async function openCell(row: BoardRowView, cell: BoardCellData): Promise<void> {
  if (!canViewSubmissions.value) return
  cellModal.open = true
  cellModal.loading = true
  cellModal.letter = cell.letter ?? ''
  cellModal.member = row
  cellModal.items = []
  try {
    cellModal.items = await (props.teamId
      ? listTeamContestCellAccepted(props.teamId, props.detail.id, row.user_id, cell.problem_id)
      : listContestCellAccepted(props.detail.id, row.user_id, cell.problem_id))
  } catch (error) {
    cellModal.open = false
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    cellModal.loading = false
  }
}

function openSubmission(item: ContestSubmissionItem): void {
  cellModal.open = false
  void router.push(`${props.contextBase}/submissions/${item.id}`)
}


let boardSequence = 0
let boardInFlight = 0
let disposed = false

async function loadBoard(silent = false): Promise<void> {
  if (props.virtualBoard) {
    emit('refresh')
    return
  }
  const seq = ++boardSequence
  boardInFlight++
  loading.value = !silent
  try {
    const latest = await (props.teamId
      ? getTeamContestBoard(props.teamId, props.detail.id, reveal.value)
      : getContestBoard(props.detail.id, reveal.value))
    if (disposed || seq !== boardSequence) return
    originalBoard.value = latest
    loaded.value = true
    syncPolling()
  } catch (error) {
    if (!disposed && seq === boardSequence && !silent) message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    boardInFlight--
    if (!disposed && seq === boardSequence) loading.value = false
  }
}

function pollBoard(): void {
  if (!document.hidden && !boardInFlight && !disposed) void loadBoard(true)
}

function shouldPoll(): boolean {
  if (document.hidden || props.virtualBoard || !props.active || !loaded.value) return false
  // 后台真实榜（reveal）看实时榜：进行中 / 封榜期都轮询（封榜期提交仍进实时榜）；
  // 普通榜封榜后读只读快照，不再轮询。
  if (reveal.value) return props.detail.status !== 'finished'
  return props.detail.status === 'running' && !props.detail.board_frozen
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
    pollTimer = window.setInterval(pollBoard, POLL_INTERVAL_MS)
  }
}

function onSearch(): void {
  page.value = 1
}

watch(
  () => props.active,
  () => {
    if (!props.virtualBoard && props.active && !loaded.value) {
      void loadBoard()
      return
    }
    syncPolling()
  },
  { immediate: true },
)

watch(() => [props.detail.status, props.detail.board_frozen], syncPolling)

watch(
  () => props.refreshToken,
  () => {
    if (loaded.value) void loadBoard(true)
  },
)

watch(
  () => route.query.reveal,
  () => {
    if (loaded.value) void loadBoard(true)
  },
)

function onVisibilityChange(): void {
  if (!document.hidden && props.active && !props.virtualBoard) pollBoard()
  syncPolling()
}
onMounted(() => document.addEventListener('visibilitychange', onVisibilityChange))
onBeforeUnmount(() => {
  disposed = true
  stopPolling()
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-2.5">
    <SearchFilterBar
      :keyword="keyword"
      :placeholder="t(showIdentifier ? 'contests.identifier.search' : 'contests.board.search')"
      @update:keyword="keyword = $event"
      @search="onSearch"
      @reset="onSearch"
    >
      <slot name="board-mode" />
      <template #actions>
        <FilterCheckbox
          v-if="userStore.isLoggedIn && showMe !== false"
          :model-value="onlyFollowing"
          :label="t('contests.board.onlyFollowing')"
          @update:model-value="onOnlyFollowingChange"
        />
        <RefreshButton :loading="loading" :disabled="actionsBusy" :label="t('action.refresh')" @click="loadBoard()" />
      </template>
    </SearchFilterBar>

    <slot name="notice" />
    <InlineNotice v-if="detail.board_frozen && !reveal" tone="warning">
      {{ t(virtualBoard ? 'contests.virtual.freeze' : 'contests.frozenHint') }}
    </InlineNotice>

    <PaginatedTable
      :columns="columns"
      :min-width="showIdentifier ? `${580 + headerCells.length * 84}px` : headerCells.length ? tracks.contestMinWidth : tracks.metadataMinWidth"
      :data="displayRows"
      :loading="loading"
      :total="filteredRows.length"
      :page="page"
      :page-size="BOARD_PAGE_SIZE"
      :empty-text="onlyFollowing ? t('contests.board.noFollowing') : t('contests.board.empty')"

      @update:page="page = $event"
    >
      <template #pager-left>
        <span class="tabular-nums">
          {{ t('contests.board.totalCount', { count: filteredRows.length }) }}
        </span>
      </template>
    </PaginatedTable>

    <CellSubmissionsDialog
      v-model:open="cellModal.open"
      :loading="cellModal.loading"
      :items="cellModal.items"
      @open-submission="openSubmission"
    >
      <template #title>
        {{ cellModal.letter }} ·
        <UserProfileLink
          v-if="cellModal.member"
          :user-id="cellModal.member.user_id"
          :nickname="cellModal.member.nickname"
        />
      </template>
    </CellSubmissionsDialog>
  </div>
</template>
