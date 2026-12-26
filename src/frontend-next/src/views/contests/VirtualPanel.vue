<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { submissionScope } from '@/utils/submissionScope'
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
import { virtualProblemPath } from '@/router/virtualContestNavigation'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import type { Board, Submission } from '@/types'
import ContestHeader from './components/ContestHeader.vue'
import ContestLoadingState from './components/ContestLoadingState.vue'
import OverviewPanel from './components/OverviewPanel.vue'
import ProblemsPanel from './components/ProblemsPanel.vue'
import StandingsPanel from './components/StandingsPanel.vue'
import SubmissionsPanel from './components/SubmissionsPanel.vue'
import VirtualShare from './components/VirtualShare.vue'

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
useNavigationCrumbTitle(() => detail.value?.title)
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
const recordsVisible = computed(() => detail.value && submissionScope(detail.value) !== 'denied')
const tab = computed(() => {
  if (!detail.value?.can_view_problems) return 'home'
  const view = route.query.view
  if ((view === 'records' || view === 'submissions') && !recordsVisible.value) return 'home'
  if (view === 'records') return 'submissions'
  return view === 'board' || view === 'problems' || view === 'submissions' ? view : 'home'
})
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

function navigate(view: string | number, record?: string) {
  void router.push({
    query: { virtual: props.sid, view: view === 'home' ? undefined : String(view), record },
  })
}
function problemHref(id: string): string | undefined {
  if (detail.value?.can_submit) return router.resolve(virtualProblemPath(route.path, props.sid, id)).href
  if (detail.value?.status === 'finished') return router.resolve(route.path + '/problems/' + id).href
}
function openRecords(id?: string) {
  navigate('submissions', id)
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
    const recordsPending = includeRecords && data.records.some((r) => ['pending', 'judging'].includes(r.status))
    nextPoll = pending.value || recordsPending
      ? Date.now() + JUDGING_POLL_MS
      : data.session.status === 'finished'
        ? Infinity
        : Date.now() + POLL_MS
    const legacyTask = route.query.task
    if (panel === 'problems' && typeof legacyTask === 'string') {
      if (data.detail.can_submit && data.detail.problems.some((p) => p.problem_id === legacyTask)) {
        void router.replace(virtualProblemPath(route.path, props.sid, legacyTask))
      } else if (data.session.status === 'finished') {
        void router.replace({ query: { virtual: props.sid, view: 'problems' } })
      }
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
  if (!document.hidden && !busy && (Date.now() >= nextPoll || (!error.value && boundary))) void refresh()
}
function onVisibilityChange(): void {
  if (document.hidden) return
  // Finished rooms remain terminal; running/scheduled rooms refresh once.
  if (detail.value?.status !== 'finished' && !busy) nextPoll = 0
  tick()
}
onMounted(() => {
  if (!userStore.isLoggedIn) {
    void router.replace({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  void refresh()
  timer = window.setInterval(tick, 1000)
  window.addEventListener('focus', tick)
  document.addEventListener('visibilitychange', onVisibilityChange)
})
onBeforeUnmount(() => {
  disposed = true
  window.clearInterval(timer)
  window.removeEventListener('focus', tick)
  document.removeEventListener('visibilitychange', onVisibilityChange)
})
</script>

<template>
  <template v-if="!state || !detail">
    <Card v-if="error" class="grid flex-1 place-items-center">
      <ErrorState :message="error" @retry="refresh" />
    </Card>
    <ContestLoadingState v-else />
  </template>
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
            <TabsTrigger value="problems" class="px-3 text-[12.5px]">{{
              t('contests.detail.tabProblems')
            }}</TabsTrigger>
            <TabsTrigger value="board" class="px-3 text-[12.5px]">{{
              t('contests.detail.tabBoard')
            }}</TabsTrigger>
            <TabsTrigger
              v-if="recordsVisible"
              @click="record && navigate('submissions')"
              value="submissions"
              class="px-3 text-[12.5px]"
              >{{ t('contests.detail.tabSubmissions') }}</TabsTrigger
            >
          </template>
        </TabsList>
        <span v-if="pending" class="ml-auto text-xs text-muted-foreground">{{
          t('contests.virtual.pending')
        }}</span>
      </div>

      <div
        v-if="tab === 'home'"
        class="flex min-h-0 flex-1 flex-col overflow-y-auto pr-1 lg:overflow-hidden"
      >
        <OverviewPanel virtual :detail="detail">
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
      <ProblemsPanel
        v-else-if="tab === 'problems'"
        virtual
        :detail="detail"
        active
        :problem-href="problemHref"
      />
      <StandingsPanel
        v-else-if="tab === 'board' && board"
        :key="state.board_mode"
        :detail="detail"
        :team-id="teamId"
        :context-base="route.path"
        active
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
        <template v-if="state.board_mode === 'history' && detail.status === 'finished'" #notice>
          <InlineNotice tone="default">{{ t('contests.virtual.final') }}</InlineNotice>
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
        :virtual-records="state.records"
        @record="openRecords"
        @refresh="refresh"
      />
      <ContestLoadingState v-else-if="!error" />
    </Tabs>
  </template>
</template>
