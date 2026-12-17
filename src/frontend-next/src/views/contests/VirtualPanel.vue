<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Info } from '@lucide/vue'

import { ApiError } from '@/api/http'
import { virtualApi, type VirtualBoard, type VirtualState } from '@/api/virtual'
import ErrorState from '@/components/common/ErrorState.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import type { Board, Submission } from '@/types'
import ContestHeader from './components/ContestHeader.vue'
import OverviewPanel from './components/OverviewPanel.vue'
import ProblemsPanel from './components/ProblemsPanel.vue'
import StandingsPanel from './components/StandingsPanel.vue'
import SubmissionsPanel from './components/SubmissionsPanel.vue'
import VirtualShare from './components/VirtualShare.vue'

const ProblemDetailView = defineAsyncComponent(() => import('../problems/ProblemDetailView.vue'))
const SubmissionResult = defineAsyncComponent(
  () => import('@/components/submission/SubmissionResult.vue'),
)
const props = defineProps<{ cid: string; sid: string; teamId: string | null }>()
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const { t } = useI18n()
const api = virtualApi(props.cid, props.sid)
const state = ref<VirtualState>()
const detail = computed(() => state.value?.detail)
const joining = ref(false)
const error = ref('')
const now = ref(Date.now())
const boardMode = ref<VirtualBoard>()
const boardReady = ref(false)
const recordsReady = ref(false)
const requestedPanel = computed(() => route.query.view === 'records' ? 'submissions' : route.query.view)
const board = computed<Board | undefined>(() => {
  const data = state.value
  if (!data || !boardReady.value) return
  return {
    contest_id: props.cid,
    rule_type: data.detail.rule_type,
    board_frozen: data.frozen,
    me: data.me,
    rows: data.rows,
  }
})
const pending = computed(() =>
  state.value?.pending ?? state.value?.records.some((r) => ['pending', 'judging'].includes(r.status)),
)
const tab = computed(() => {
  if (!detail.value?.can_view_problems) return 'home'
  const view = route.query.view
  if (view === 'records') return 'submissions'
  return view === 'board' || view === 'problems' || view === 'submissions' ? view : 'home'
})
const selected = computed(() =>
  tab.value === 'problems' && detail.value?.can_submit
    ? detail.value.problems.find((p) => p.problem_id === route.query.task)
    : undefined,
)
const record = computed(() =>
  tab.value === 'submissions' && recordsReady.value
    ? state.value?.records.find((r) => r.id === route.query.record)
    : undefined,
)
const result = ref<Submission>()
const resultError = ref('')
const instructions = computed(() => {
  if (!state.value?.joined) {
    if (detail.value?.status === 'finished') return t('contests.virtual.closed')
    return detail.value?.status === 'running'
      ? t('contests.virtual.late')
      : t('contests.virtual.invite')
  }
  if (detail.value?.status === 'finished') return t('contests.virtual.finished')
  return detail.value?.status === 'scheduled'
    ? t('contests.virtual.waiting')
    : t('contests.virtual.instructions')
})

function navigate(view: string | number, task?: string, record?: string) {
  void router.push({
    query: { virtual: props.sid, view: view === 'home' ? undefined : String(view), task, record },
  })
}
function openProblem(id: string) {
  if (detail.value?.can_submit) navigate('problems', id)
  else if (detail.value?.status === 'finished') void router.push(route.path + '/problems/' + id)
}
function openRecords(id?: string) {
  navigate('submissions', undefined, id)
}
function changeBoard(value: unknown) {
  if (value !== 'room' && value !== 'history') return
  boardMode.value = value
}

const POLL_MS = 15000
const JUDGING_POLL_MS = 2500
let offset = 0
let nextPoll = 0
let timer: number | undefined
let busy = false
let queued = false
let disposed = false
async function refresh() {
  if (disposed) return
  if (busy) {
    queued = true
    return
  }
  busy = true
  try {
    const panel = requestedPanel.value
    const mode = boardMode.value
    const includeBoard = panel === 'board'
    const includeRecords = panel === 'submissions'
    const data = await api.state(includeBoard ? mode : undefined, { includeBoard, includeRecords })
    if (disposed || panel !== requestedPanel.value || mode !== boardMode.value) return
    if (data.session.team_id !== props.teamId) {
      throw new ApiError(3001, t('common.loadFailed'))
    }
    offset = Date.parse(data.now) - Date.now()
    now.value = Date.now() + offset
    boardReady.value = includeBoard
    recordsReady.value = includeRecords
    state.value = data
    error.value = ''
    nextPoll = pending.value
      ? Date.now() + JUDGING_POLL_MS
      : data.session.status === 'finished'
        ? Infinity
        : Date.now() + POLL_MS
    if (data.session.status === 'finished' && route.query.task) {
      void router.replace({ query: { virtual: props.sid, view: 'problems' } })
    }
  } catch (e) {
    if (disposed) return
    error.value = e instanceof Error ? e.message : t('common.loadFailed')
    const denied = e instanceof ApiError && e.code >= 2000 && e.code < 4000
    if (denied) {
      state.value = undefined
      boardReady.value = false
      recordsReady.value = false
    }
    nextPoll = denied ? Infinity : Date.now() + POLL_MS
  } finally {
    busy = false
    if (queued) {
      queued = false
      void refresh()
    }
  }
}

async function join() {
  if (joining.value) return
  joining.value = true
  try {
    await api.join()
    await refresh()
  } catch (e) {
    message.error(e instanceof Error ? e.message : t('common.operationFailed'))
    await refresh()
  } finally {
    joining.value = false
  }
}

watch([requestedPanel, boardMode], () => {
  boardReady.value = false
  recordsReady.value = false
  void refresh()
})

watch([() => record.value?.id, () => record.value?.status], async ([id], _previous, onCleanup) => {
  let stale = false
  onCleanup(() => {
    stale = true
  })
  result.value = undefined
  resultError.value = ''
  if (!id) return
  try {
    const response = await api.result(id)
    if (!stale) result.value = response
  } catch (e) {
    if (!stale) resultError.value = e instanceof Error ? e.message : t('common.loadFailed')
  }
})

function tick() {
  now.value = Date.now() + offset
  const contest = detail.value
  const boundary =
    contest &&
    ((contest.status === 'scheduled' && now.value >= Date.parse(contest.start_time)) ||
      (contest.status === 'running' &&
        (now.value >= Date.parse(contest.end_time) ||
          (!contest.board_frozen &&
            contest.freeze_time &&
            now.value >= Date.parse(contest.freeze_time)))))
  if (!busy && (Date.now() >= nextPoll || (!error.value && boundary))) void refresh()
}
onMounted(() => {
  if (!userStore.isLoggedIn) {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  void refresh()
  timer = window.setInterval(tick, 1000)
  window.addEventListener('focus', tick)
})
onBeforeUnmount(() => {
  disposed = true
  window.clearInterval(timer)
  window.removeEventListener('focus', tick)
})
</script>

<template>
  <Card v-if="!state || !detail" class="grid flex-1 place-items-center">
    <ErrorState v-if="error" :message="error" @retry="refresh" />
    <span v-else class="text-sm text-muted-foreground">{{ t('contests.virtual.loading') }}</span>
  </Card>
  <template v-else>
    <ContestHeader virtual :detail="detail" :now="now" :registering="joining" @register="join">
      <template #share>
        <VirtualShare v-if="state.joined && detail.status !== 'finished'" :session="state.session" />
      </template>
      <Button
        v-if="state.joined && detail.status === 'finished'"
        size="sm"
        variant="outline"
        @click="router.push({ query: { tab: 'problems' } })"
        >{{ t('contests.virtual.practice') }}</Button
      >
    </ContestHeader>

    <InlineNotice v-if="error" tone="danger">{{ error }}</InlineNotice>
    <Tabs :model-value="tab" class="min-h-0 flex-1 gap-2" @update:model-value="navigate">
      <div class="flex flex-wrap items-center gap-2">
        <TabsList class="max-w-full shrink-0 overflow-x-auto overflow-y-hidden">
          <TabsTrigger value="home" class="px-3 text-[12.5px]">{{
            t('contests.detail.tabHome')
          }}</TabsTrigger>
          <template v-if="detail.can_view_problems">
            <TabsTrigger
              @click="selected && navigate('problems')"
              value="problems"
              class="px-3 text-[12.5px]"
              >{{ t('contests.detail.tabProblems') }}</TabsTrigger
            >
            <TabsTrigger value="board" class="px-3 text-[12.5px]">{{
              t('contests.detail.tabBoard')
            }}</TabsTrigger>
            <TabsTrigger
              @click="record && navigate('submissions')"
              value="submissions"
              class="px-3 text-[12.5px]"
              >{{ t('contests.detail.tabSubmissions') }}</TabsTrigger
            >
          </template>
        </TabsList>
        <div v-if="selected" class="flex gap-1 overflow-x-auto">
          <Button
            v-for="p in detail.problems"
            :key="p.problem_id"
            size="sm"
            :variant="selected.problem_id === p.problem_id ? 'default' : 'outline'"
            @click="openProblem(p.problem_id)"
            >{{ p.letter }}</Button
          >
        </div>
        <span v-if="pending" class="ml-auto text-xs text-muted-foreground">{{
          t('contests.virtual.pending')
        }}</span>
      </div>

      <div
        v-if="tab === 'home'"
        class="flex min-h-0 flex-1 flex-col overflow-y-auto pr-1 lg:overflow-hidden"
      >
        <OverviewPanel :detail="detail">
          <template #announcement>
            <Card class="flex min-h-0 flex-col gap-3 p-4 lg:flex-1 lg:overflow-auto">
              <h2 class="flex items-center gap-2 text-[13.5px] font-semibold">
                <Info class="size-4 text-muted-foreground" />{{ t('contests.virtual.info') }}
              </h2>
              <div class="space-y-2 text-[13px] leading-6 text-muted-foreground">
                <p class="text-foreground">{{ instructions }}</p>
                <p>{{ t('contests.virtual.hint') }}</p>
                <p>{{ t('contests.virtual.shareHint') }}</p>
              </div>
            </Card>
          </template>
        </OverviewPanel>
      </div>
      <div v-else-if="selected" class="min-h-0 flex-1">
        <ProblemDetailView
          :key="selected.problem_id"
          :attempt="{ cid, sid, pid: selected.problem_id }"
          @records="openRecords"
        />
      </div>
      <ProblemsPanel
        v-else-if="tab === 'problems'"
        virtual
        :detail="detail"
        active
        @open="openProblem"
      />
      <StandingsPanel
        v-else-if="tab === 'board' && board"
        :key="state.board_mode"
        :detail="detail"
        :team-id="teamId"
        :context-base="route.path"
        active
        page-active
        :refresh-token="0"
        :virtual-board="board"
        @refresh="refresh"
      >
        <template #board-mode>
          <Select :model-value="state.board_mode" @update:model-value="changeBoard">
            <SelectTrigger class="h-9 w-[160px] text-[13px]"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="room">{{ t('contests.virtual.room') }}</SelectItem>
              <SelectItem value="history">{{ t('contests.virtual.replay') }}</SelectItem>
            </SelectContent>
          </Select>
        </template>
        <template v-if="state.board_mode === 'history'" #notice>
          <InlineNotice tone="default">{{
            t(detail.status === 'finished' ? 'contests.virtual.final' : 'contests.virtual.live')
          }}</InlineNotice>
        </template>
      </StandingsPanel>
      <div v-else-if="record" class="min-h-0 flex-1 overflow-auto">
        <InlineNotice v-if="resultError" tone="danger">{{ resultError }}</InlineNotice>
        <SubmissionResult v-else-if="result" :submission="result" />
      </div>
      <SubmissionsPanel
        v-else-if="tab === 'submissions' && recordsReady"
        :detail="detail"
        :team-id="teamId"
        :context-base="route.path"
        active
        :personal-records="state.records"
        @record="openRecords"
        @refresh="refresh"
      />
      <div v-else class="grid flex-1 place-items-center text-sm text-muted-foreground">
        {{ t('contests.virtual.loading') }}
      </div>
    </Tabs>
  </template>
</template>
