<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 比赛详情（公开赛 / 团队比赛共用）：
 * 主页（公告 + 时间安排 + 说明）/ 题目 / 榜单 / 提交记录四个 tab。
 * 题目进入比赛上下文写题页；榜单封榜展示冻结快照，进行中 15s 轮询；
 * 提交记录比赛期间仅管理角色可见，赛后对所有登录用户开放。
 * 时钟与榜单轮询随组件挂载启动、卸载停止。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { getContest, registerContest, updateParticipantIdentifier } from '@/api/contests'
import { getTeamContest, registerTeamContest, updateTeamParticipantIdentifier } from '@/api/teams'
import ErrorState from '@/components/common/ErrorState.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Card } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { message } from '@/utils/feedback'
import { contestDetailRefreshDue, submissionClock } from '@/composables/submissionClock'
import { useUserStore } from '@/stores/user'
import VirtualEntry from './components/VirtualEntry.vue'
import VirtualPanel from './VirtualPanel.vue'
import ContestHeader from './components/ContestHeader.vue'
import ContestLoadingState from './components/ContestLoadingState.vue'
import OverviewPanel from './components/OverviewPanel.vue'
import ProblemsPanel from './components/ProblemsPanel.vue'
import RegisterDialog from './components/RegisterDialog.vue'
import StandingsPanel from './components/StandingsPanel.vue'
import SubmissionsPanel from './components/SubmissionsPanel.vue'
import type { ContestDetail } from '@/types'

type ContestTab = 'home' | 'problems' | 'board' | 'submissions'
const TAB_KEYS: ContestTab[] = ['home', 'problems', 'board', 'submissions']

function tabFromQuery(raw: unknown): ContestTab {
  const value = typeof raw === 'string' ? raw : ''
  return (TAB_KEYS as string[]).includes(value) ? (value as ContestTab) : 'home'
}

const userStore = useUserStore()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const contestId = computed(() => String(route.params.cid ?? route.params.id))
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
const contextBase = computed(() => route.path.replace(/\/$/, ''))

const detail = ref<ContestDetail | null>(null)
useNavigationCrumbTitle(() => route.query.virtual ? null : detail.value?.title)
const loading = ref(true)
const registering = ref(false)
const registerOpen = ref(false)
const boardRefreshToken = ref(0)
/** 每秒推进的时钟：倒计时展示与「是否已开赛」的实时判定共用 */
const nowTick = ref(Date.now())

const requestedTab = tabFromQuery(route.query.tab)
const activeTab = ref<ContestTab>(requestedTab)
const mountedTabs = ref<Set<ContestTab>>(new Set<ContestTab>(['home', requestedTab]))
/** 赛前被可见性拦下的深链 tab：开赛后自动恢复 */
const pendingTab = ref<ContestTab | null>(null)
watch(activeTab, (tab) => {
  mountedTabs.value.add(tab)
})

/** 权限展示使用服务器能力快照；倒计时仅触发边界刷新，不自行打开权限。 */
const moduleTabsVisible = computed(() => Boolean(detail.value?.can_view_problems))

/** 被赛前隐藏的模块 tab 一律回落主页 */
function clampTab(tab: ContestTab): ContestTab {
  return tab === 'home' || moduleTabsVisible.value ? tab : 'home'
}

function tabClass(tab: ContestTab, layout: string): string {
  return activeTab.value === tab ? layout : 'hidden'
}

/**
 * tab 与 URL query 同步（?tab=problems）：切换 tab 用 replace，不在历史栈堆积 tab，
 * 浏览器回退直接离开详情页；replace=true 同时用于可见性拦截等非用户操作。
 */
function syncTabToUrl(tab: ContestTab, replace = false): void {
  const target = tab === 'home' ? undefined : tab
  const current = typeof route.query.tab === 'string' ? route.query.tab : undefined
  if (current === target) return
  const query = { ...route.query }
  if (target) query.tab = target
  else delete query.tab
  const location = { query }
  if (replace) void router.replace(location)
  else void router.push(location)
}

watch(moduleTabsVisible, (visible) => {
  if (!visible && activeTab.value !== 'home') {
    activeTab.value = 'home'
    syncTabToUrl('home', true)
  }
})

watch(
  () => route.query.tab,
  (raw) => {
    const next = tabFromQuery(raw)
    // 详情未就绪时先按查询参数进入，加载完成后再按可见性校正（修复旧页面深链被吞）
    const applied = detail.value ? clampTab(next) : next
    pendingTab.value = applied === next ? null : next
    activeTab.value = applied
  },
)

/** 开赛刷新后恢复赛前被拦下的深链 tab（如 ?tab=problems） */
function restorePendingTab(): void {
  const requested = pendingTab.value
  if (!requested || clampTab(requested) !== requested) return
  pendingTab.value = null
  activeTab.value = requested
  syncTabToUrl(requested, true)
}

let loadSeq = 0
const clock = submissionClock()

async function load(silent = false): Promise<void> {
  const seq = ++loadSeq
  if (!silent) loading.value = true
  try {
    const data = await (teamId.value
      ? getTeamContest(teamId.value, contestId.value)
      : getContest(contestId.value))
    if (seq !== loadSeq) return
    clock.sync(data.server_now)
    nowTick.value = clock.now()
    detail.value = data
    const next = clampTab(activeTab.value)
    if (next !== activeTab.value) activeTab.value = next
    restorePendingTab()
  } catch (error) {
    if (seq === loadSeq && !silent) message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function onTabChange(value: string | number): void {
  const next = value as ContestTab
  activeTab.value = next
  syncTabToUrl(next, true)
}

function problemHref(problemId: string): string {
  return router.resolve(`${contextBase.value}/problems/${problemId}`).href
}

function goEdit(): void {
  if (detail.value?.status !== 'scheduled') return
  void router.push(
    teamId.value
      ? `/teams/${teamId.value}/contests/${contestId.value}/edit/basic`
      : `/admin/contests/${contestId.value}/edit/basic`,
  )
}

function goTools(): void {
  void router.push(
    teamId.value
      ? `/teams/${teamId.value}/contests/${contestId.value}/tools`
      : `/admin/contests/${contestId.value}/tools`,
  )
}

function goRealBoard(): void {
  if (!teamId.value) return
  void router.push(`/teams/${teamId.value}/contests/${contestId.value}/board`)
}

async function register(value?: string): Promise<void> {
  if (!detail.value || registering.value) return
  registering.value = true
  try {
    const id = detail.value.id
    if (detail.value.my_registration === 'registered' && value != null) {
      if (teamId.value) await updateTeamParticipantIdentifier(teamId.value, id, value)
      else await updateParticipantIdentifier(id, value)
    } else if (teamId.value) await registerTeamContest(teamId.value, id, value)
    else await registerContest(id, value)
    message.success(t('common.success'))
    registerOpen.value = false
    await load(true)
    boardRefreshToken.value += 1
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    registering.value = false
  }
}

// ---- 倒计时时钟 ----

let clockTimer: number | null = null
let boundaryBusy = false
function syncTimeBoundaries(): void {
  const current = detail.value
  if (!document.hidden && !boundaryBusy && current && !route.query.virtual && contestDetailRefreshDue(clock, nowTick.value, current, userStore.isLoggedIn)) {
    boundaryBusy = true
    void load(true).finally(() => { boundaryBusy = false })
  }
}

function tickClock(): void {
  nowTick.value = clock.now()
  syncTimeBoundaries()
}
function onVisibilityChange(): void {
  if (!document.hidden) tickClock()
}
function startClock(): void {
  if (clockTimer !== null) return
  clockTimer = window.setInterval(tickClock, 1000)
  document.addEventListener('visibilitychange', onVisibilityChange)
}

function stopClock(): void {
  document.removeEventListener('visibilitychange', onVisibilityChange)
  if (clockTimer !== null) {
    window.clearInterval(clockTimer)
    clockTimer = null
  }
}

watch(() => route.query.virtual, (sid) => {
  if (!sid && !detail.value) void load()
  if (sid) registerOpen.value = false
})

onMounted(() => {
  if (!route.query.virtual) void load()
  startClock()
})


onBeforeUnmount(stopClock)
</script>

<template>
  <WorkbenchShell>
    <div class="flex min-h-0 flex-1 flex-col gap-3">
      <VirtualPanel
        v-if="route.query.virtual"
        :key="String(route.query.virtual)"
        :cid="contestId"
        :team-id="teamId"
        :sid="String(route.query.virtual)"
      />
      <template v-else-if="!detail">
        <ContestLoadingState v-if="loading" />
        <Card v-else class="grid flex-1 place-items-center">
          <div class="flex flex-col items-center gap-3 py-16">
            <ErrorState :message="t('common.loadFailed')" @retry="load" />
          </div>
        </Card>
      </template>

      <template v-else>
        <ContestHeader
          :detail="detail"
          :now="nowTick"
          :registering="registering"
          :can-view-real-board="Boolean(teamId) && Boolean(detail.can_manage)"
          @register="registerOpen = true"
          @edit="goEdit"
          @tools="goTools"
          @view-real-board="goRealBoard"
        >
          <VirtualEntry v-if="userStore.isLoggedIn && detail.can_submit && !detail.board_frozen && detail.status === 'finished'" :detail="detail" />
        </ContestHeader>

        <Tabs
          :model-value="activeTab"
          :unmount-on-hide="false"
          class="min-h-0 flex-1 gap-2"
          @update:model-value="onTabChange"
        >
          <TabsList class="max-w-full shrink-0 overflow-x-auto overflow-y-hidden">
            <TabsTrigger value="home" class="px-3 text-[12.5px]">
              {{ t('contests.detail.tabHome') }}
            </TabsTrigger>
            <TabsTrigger v-if="moduleTabsVisible" value="problems" class="px-3 text-[12.5px]">
              {{ t('contests.detail.tabProblems') }}
            </TabsTrigger>
            <TabsTrigger v-if="moduleTabsVisible" value="board" class="px-3 text-[12.5px]">
              {{ t('contests.detail.tabBoard') }}
            </TabsTrigger>
            <TabsTrigger
              v-if="moduleTabsVisible"
              value="submissions"
              class="px-3 text-[12.5px]"
            >
              {{ t('contests.detail.tabSubmissions') }}
            </TabsTrigger>
          </TabsList>

          <TabsContent
            v-if="mountedTabs.has('home')"
            value="home"
            :class="tabClass('home', 'flex min-h-0 flex-col overflow-y-auto pr-1 lg:overflow-hidden')"
          >
            <OverviewPanel :detail="detail" :active="activeTab === 'home'" :account-id="userStore.user?.id ?? (userStore.isLoggedIn ? undefined : 'guest')" />
          </TabsContent>

          <TabsContent
            v-if="moduleTabsVisible && mountedTabs.has('problems')"
            value="problems"
            :class="tabClass('problems', 'flex min-h-0 flex-col')"
          >
            <ProblemsPanel
              :detail="detail"
              :team-id="teamId"
              :active="activeTab === 'problems'"
              :problem-href="problemHref"
            />
          </TabsContent>

          <TabsContent
            v-if="moduleTabsVisible && mountedTabs.has('board')"
            value="board"
            :class="tabClass('board', 'flex min-h-0 flex-col')"
          >
            <StandingsPanel
              :detail="detail"
              :team-id="teamId"
              :context-base="contextBase"
              :active="activeTab === 'board'"
              :refresh-token="boardRefreshToken"
            />
          </TabsContent>

          <TabsContent
            v-if="moduleTabsVisible && mountedTabs.has('submissions')"
            value="submissions"
            :class="tabClass('submissions', 'flex min-h-0 flex-col')"
          >
            <SubmissionsPanel
              :detail="detail"
              :team-id="teamId"
              :context-base="contextBase"
              :active="activeTab === 'submissions'"
              :refresh-scope="() => load(true)"
            />
          </TabsContent>
        </Tabs>
      </template>
    </div>

    <RegisterDialog
      v-if="detail"
      v-model:open="registerOpen"
      :detail="detail"
      :registering="registering"
      @confirm="register"
    />
  </WorkbenchShell>
</template>
