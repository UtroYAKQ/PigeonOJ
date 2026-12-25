<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import ContestManagementSkeleton from './contest-components/ContestManagementSkeleton.vue'
import { Copy, ExternalLink, LayoutList, MonitorPlay, RotateCw, Snowflake } from '@lucide/vue'

import {
  delayContestStart,
  extendContest,
  getContest,
  unfreezeContestBoard,
  updateContestAnnouncement,
  updateContestFreezeTime,
} from '@/api/contests'
import {
  delayTeamContestStart,
  extendTeamContest,
  getTeamContest,
  unfreezeTeamContestBoard,
  updateTeamContestAnnouncement,
  updateTeamContestFreezeTime,
} from '@/api/teams'
import OverflowText from '@/components/common/OverflowText.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useUserStore } from '@/stores/user'
import StandingsPanel from '@/views/contests/components/StandingsPanel.vue'
import SubmissionsPanel from '@/views/contests/components/SubmissionsPanel.vue'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { TooltipHint } from '@/components/ui/tooltip'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { Button } from '@/components/ui/button'
import { copyToClipboard } from '@/utils/clipboard'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import { goBackOrFallback } from '@/utils/navigation'
import type { ContestDetail } from '@/types'
import ContestAnnouncementCard from './contest-components/ContestAnnouncementCard.vue'
import ContestScheduleCard from './contest-components/ContestScheduleCard.vue'
import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import ContestInviteLinkSettings from '@/components/contests/ContestInviteLinkSettings.vue'
import ContestToolsStats from './contest-components/ContestToolsStats.vue'
import ContestToolCard from './contest-components/ContestToolCard.vue'
import ContestRegistrationsPanel from './contest-components/ContestRegistrationsPanel.vue'
import AdminContestBasicView from './AdminContestBasicView.vue'
import AdminContestArrangeView from './AdminContestArrangeView.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const contestId = computed(() => String(route.params.cid))
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
const listFallback = computed(() => (teamId.value ? `/teams/${teamId.value}` : '/admin/contests'))
const contextBase = computed(() =>
  teamId.value
    ? `/teams/${teamId.value}/contests/${contestId.value}`
    : `/contests/${contestId.value}`,
)
const adminContextBase = computed(() =>
  teamId.value
    ? `/teams/${teamId.value}/contests/${contestId.value}`
    : `/admin/contests/${contestId.value}`,
)
const loading = ref(false)
const contest = ref<ContestDetail | null>(null)
const refreshToken = ref(0)
let loadSequence = 0

const announcementDraft = ref('')
const announcementSaving = ref(false)
const unfreezing = ref(false)
const freezeSaving = ref(false)
const freezeDraft = ref<number | null>(null)
/** 正在延时的分钟数（null = 空闲） */
const extendingMinutes = ref<number | null>(null)
/** 正在延迟开赛的分钟数（null = 空闲） */
const delayingMinutes = ref<number | null>(null)
const childSaving = ref(false)
const confirming = ref(false)
const writing = computed(() => childSaving.value || announcementSaving.value || unfreezing.value
  || freezeSaving.value || extendingMinutes.value !== null || delayingMinutes.value !== null || confirming.value)
const actionsBusy = computed(() => loading.value || writing.value)
const canManage = computed(() => contest.value?.can_manage === true)


const isAfterContest = computed(() => contest.value?.status === 'finished')
const canUnfreeze = computed(() => Boolean(contest.value?.board_frozen && isAfterContest.value))
const canViewRealBoard = computed(
  () => Boolean(contest.value) && contest.value?.status !== 'scheduled',
)
/** 滚榜仅支持 ACM：赛制不符时入口禁用（后端 scoreboard-show 亦返回 3002） */
const canScrollboard = computed(() => isAfterContest.value && contest.value?.rule_type === 'ACM')
const canPreEdit = computed(() => canManage.value && contest.value?.status === 'scheduled')
const canDelay = computed(() => canManage.value && contest.value?.status === 'scheduled')
/** 延时只在比赛进行中可用：结束即终态，后端 finished 返回 3002 */
const canExtend = computed(() => canManage.value && contest.value?.status === 'running')
const canAdjustFreeze = computed(
  () =>
    canManage.value && contest.value?.status !== 'finished' && !contest.value?.board_frozen,
)
const announcementDirty = computed(
  () => announcementDraft.value !== (contest.value?.announcement ?? ''),
)


const canOpenRegistrations = computed(() => canManage.value && (userStore.isAdmin || Boolean(teamId.value)))

const canOpenInvite = computed(() => contest.value?.can_manage && contest.value.visibility === 'unlisted')
const inviteLinkActive = ref(false)
const canOpenBoard = computed(
  () => canViewRealBoard.value && canManage.value,
)
const canOpenSubmissions = computed(
  () =>
    canManage.value &&
    contest.value?.submissions_scope === 'all',
)
const tab = computed(() => {
  const requested = route.query.tab
  if (requested === 'registrations' && canOpenRegistrations.value) return requested
  if (canPreEdit.value) {
    if (requested === 'settings') return 'basic'
    if (requested === 'basic' || requested === 'problems') return requested
  }
  if (requested === 'invite' && canOpenInvite.value) return requested
  if (requested === 'board' && canOpenBoard.value) return requested
  if (requested === 'submissions' && canOpenSubmissions.value) return requested
  return 'overview'
})

function changeTab(value: string | number): void {
  if (actionsBusy.value) return
  if (value === 'registrations' && !canOpenRegistrations.value) return
  if ((value === 'basic' || value === 'problems') && !canPreEdit.value) return
  if (value === 'invite' && !canOpenInvite.value) return
  if (value === 'board' && !canOpenBoard.value) return
  if (value === 'submissions' && !canOpenSubmissions.value) return
  void router.replace({
    query: { ...route.query, tab: value === 'overview' ? undefined : value },
  })
}

async function reloadContest(): Promise<void> {
  const id = contestId.value
  const team = teamId.value
  const detail = await (teamId.value
    ? getTeamContest(teamId.value, id)
    : getContest(id))
  if (id !== contestId.value || team !== teamId.value) return
  contest.value = detail
  inviteLinkActive.value = detail.invite_link_active === true
  announcementDraft.value = detail.announcement ?? ''
  freezeDraft.value = detail.freeze_time ? new Date(detail.freeze_time).getTime() : null
}

async function load(): Promise<void> {
  const seq = ++loadSequence
  loading.value = true
  try {
    await reloadContest()
    if (seq === loadSequence) refreshToken.value++
  } catch (error) {
    if (seq !== loadSequence) return
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    goBackOrFallback(router, listFallback.value)
  } finally {
    if (seq === loadSequence) loading.value = false
  }
}

async function saveAnnouncement(): Promise<void> {
  if (!canManage.value || !announcementDirty.value || actionsBusy.value) return
  announcementSaving.value = true
  try {
    await (teamId.value
      ? updateTeamContestAnnouncement(teamId.value, contestId.value, announcementDraft.value)
      : updateContestAnnouncement(contestId.value, announcementDraft.value))
    message.success(t('common.success'))
    await reloadContest()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    announcementSaving.value = false
  }
}

async function askAction(options: Parameters<typeof confirmDialog>[0]): Promise<boolean> {
  if (actionsBusy.value) return false
  confirming.value = true
  try {
    return await confirmDialog(options)
  } finally {
    confirming.value = false
  }
}

async function doUnfreeze(): Promise<void> {
  if (!canManage.value || !canUnfreeze.value || actionsBusy.value) return
  const ok = await askAction({
    title: t('contests.detail.unfreeze'),
    content: t('contests.detail.unfreezeConfirm'),
    positiveText: t('contests.detail.unfreeze'),
    negativeText: t('action.cancel'),
  })
  if (!ok || !canManage.value || !canUnfreeze.value || actionsBusy.value) return
  unfreezing.value = true
  try {
    await (teamId.value
      ? unfreezeTeamContestBoard(teamId.value, contestId.value)
      : unfreezeContestBoard(contestId.value))
    message.success(t('common.success'))
    await reloadContest()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    unfreezing.value = false
  }
}

function delayTargetIso(extraMinutes: number): string {
  const currentStart = contest.value ? Date.parse(contest.value.start_time) : Date.now()
  const base = Number.isNaN(currentStart) ? Date.now() : currentStart
  return new Date(base + extraMinutes * 60 * 1000).toISOString()
}

async function doDelayStart(minutes: number): Promise<void> {
  if (!canDelay.value || actionsBusy.value) return
  const startIso = delayTargetIso(minutes)
  const ok = await askAction({
    title: t('contests.tools.delayStart'),
    content: t('contests.tools.delayConfirm', {
      minutes,
      time: formatDateTime(startIso),
    }),
    positiveText: t('contests.tools.delayStart'),
    negativeText: t('action.cancel'),
  })
  if (!ok || !canDelay.value || actionsBusy.value) return
  delayingMinutes.value = minutes
  try {
    await (teamId.value
      ? delayTeamContestStart(teamId.value, contestId.value, minutes)
      : delayContestStart(contestId.value, minutes))
    message.success(t('common.success'))
    await reloadContest()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    delayingMinutes.value = null
  }
}

function extendTargetIso(extraMinutes: number): string {
  const currentEnd = contest.value ? Date.parse(contest.value.end_time) : Date.now()
  const base = Number.isNaN(currentEnd) ? Date.now() : currentEnd
  return new Date(Math.max(base, Date.now()) + extraMinutes * 60 * 1000).toISOString()
}

async function doExtend(extraMinutes: number): Promise<void> {
  if (!canExtend.value || actionsBusy.value) return
  const endIso = extendTargetIso(extraMinutes)
  const ok = await askAction({
    title: t('contests.tools.extend'),
    content: t('contests.tools.extendConfirm', { time: formatDateTime(endIso) }),
    positiveText: t('contests.tools.extend'),
    negativeText: t('action.cancel'),
  })
  if (!ok || !canExtend.value || actionsBusy.value) return
  extendingMinutes.value = extraMinutes
  try {
    await (teamId.value
      ? extendTeamContest(teamId.value, contestId.value, endIso)
      : extendContest(contestId.value, endIso))
    message.success(t('common.success'))
    await reloadContest()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    extendingMinutes.value = null
  }
}

async function saveFreezeTime(): Promise<void> {
  if (!canAdjustFreeze.value || actionsBusy.value) return
  const iso = freezeDraft.value == null ? null : new Date(freezeDraft.value).toISOString()
  const dueNow = iso != null && contest.value?.status === 'running' && Date.parse(iso) <= Date.now()
  if (dueNow) {
    const ok = await askAction({
      title: t('contests.tools.freezeAt'),
      content: t('contests.tools.freezeNowConfirm'),
      positiveText: t('contests.tools.freezeSave'),
      negativeText: t('action.cancel'),
    })
    if (!ok || !canAdjustFreeze.value || actionsBusy.value) return
  }
  freezeSaving.value = true
  try {
    await (teamId.value
      ? updateTeamContestFreezeTime(teamId.value, contestId.value, iso)
      : updateContestFreezeTime(contestId.value, iso))
    message.success(t('common.success'))
    await reloadContest()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    freezeSaving.value = false
  }
}

async function copyContestLink(): Promise<void> {
  if (actionsBusy.value || !contest.value) return
  const url = `${window.location.origin}${contextBase.value}`
  const ok = await copyToClipboard(url)
  if (ok) message.success(t('contests.tools.copied'))
  else message.error(t('common.copyFailed'))
}


function openContest(): void {
  if (actionsBusy.value || !contest.value) return
  void router.push(contextBase.value)
}

function openPublicBoard(): void {
  if (actionsBusy.value || !canViewRealBoard.value || !canManage.value) return
  void router.push({ path: contextBase.value, query: { tab: 'board' } })
}

function openScrollboard(): void {
  if (!canScrollboard.value || !canManage.value || actionsBusy.value) return
  const query = new URLSearchParams({ contest_id: contestId.value })
  if (teamId.value) query.set('team_id', teamId.value)
  window.open(`/scrollboard.html?${query.toString()}`, '_blank', 'noopener')
}

watch([contestId, teamId], () => {
  contest.value = null
  void load()
}, { immediate: true })
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <h1 class="min-w-0 text-xl font-semibold leading-tight tracking-tight">
        <OverflowText v-if="contest" :text="contest.title" class="min-w-0" />
        <template v-else>{{ t('contests.tools.title') }}</template>
      </h1>
    </template>

    <template v-if="tab !== 'registrations'" #actions>
      <div v-if="loading && !contest" class="ml-auto flex gap-2">
        <Skeleton class="size-9" />
        <Skeleton class="h-9 w-24" />
      </div>
      <div v-else-if="contest" class="ml-auto flex flex-wrap items-center justify-end gap-2" :class="{ 'lg:hidden': tab === 'overview' && canManage }">
        <TooltipHint :text="t('contests.tools.copyLink')">
          <Button variant="ghost" size="icon" :aria-label="t('contests.tools.copyLink')" :disabled="actionsBusy" @click="copyContestLink">
            <Copy class="size-4" />
          </Button>
        </TooltipHint>
        <TooltipHint :text="t('contests.tools.openContest')">
          <Button variant="outline" size="icon" class="sm:hidden" :aria-label="t('contests.tools.openContest')" :disabled="actionsBusy" @click="openContest">
            <ExternalLink class="size-4" />
          </Button>
        </TooltipHint>
        <Button variant="outline" class="hidden sm:inline-flex" :disabled="actionsBusy" @click="openContest">
          {{ t('contests.tools.openContest') }}
        </Button>
      </div>
    </template>

    <ContestManagementSkeleton v-if="loading && !contest" variant="overview" />

    <template v-else-if="contest">
      <div class="mb-3 flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted-foreground">
        <ContestStatusBadge :status="contest.status" />
        <ToneBadge
          v-if="contest.board_frozen"
          tone="warning"
          :label="t('contests.boardFrozenTag')"
        />
        <span>
          {{ t(contest.contest_type === 'team' ? 'contests.list.typeTeam' : 'contests.list.typePublic') }}
          · {{ contest.rule_type }}
        </span>
        <span v-if="tab !== 'overview'">{{ t('contests.list.registeredCount', { count: contest.registered_count }) }}</span>
        <span class="tabular-nums">{{ formatDateTime(contest.start_time) }} – {{ formatDateTime(contest.end_time) }}</span>
      </div>
      <Tabs
        :model-value="tab"
        class="flex flex-col"
        :class="tab === 'overview' ? 'shrink-0 lg:min-h-0 lg:flex-1' : 'min-h-0 flex-1'"
        @update:model-value="changeTab"
      >
        <TabsList class="max-w-full shrink-0 self-start justify-start overflow-x-auto overscroll-x-contain [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <TabsTrigger value="overview" :disabled="writing">{{ t('contests.tools.overview') }}</TabsTrigger>
          <TabsTrigger v-if="canOpenRegistrations" value="registrations" :disabled="writing">
            {{ t('contests.tools.registrations') }}
          </TabsTrigger>
          <TabsTrigger v-if="canOpenBoard" value="board" :disabled="writing">{{ t('contests.tools.realBoard') }}</TabsTrigger>
          <TabsTrigger v-if="canOpenSubmissions" value="submissions" :disabled="writing">
            {{ t('contests.detail.tabSubmissions') }}
          </TabsTrigger>
          <TabsTrigger v-if="canPreEdit" value="basic" :disabled="writing">{{ t('contests.wizard.basic') }}</TabsTrigger>
          <TabsTrigger v-if="canPreEdit" value="problems" :disabled="writing">{{ t('contests.wizard.arrange') }}</TabsTrigger>
          <TabsTrigger v-if="canOpenInvite" value="invite" :disabled="writing">{{ t('contests.invite.link') }}</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" class="mt-2.5 flex flex-col gap-3 lg:min-h-0">
          <ContestToolsStats :contest="contest" />

          <div class="grid items-start gap-3 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,3fr)_minmax(280px,2fr)] lg:items-stretch">
            <ContestAnnouncementCard
              v-if="canManage"
              :busy="actionsBusy"
              v-model="announcementDraft"
              :published="contest.announcement"
              :status="contest.status"
              :saving="announcementSaving"
              :dirty="announcementDirty"
              :updated-at="contest.announcement_updated_at"
              @save="saveAnnouncement"
            />

            <div class="flex min-w-0 flex-col gap-3 lg:min-h-0 lg:overflow-y-auto lg:[scrollbar-width:none]">
              <ContestScheduleCard
                :busy="actionsBusy"
                v-if="canDelay || canExtend || canAdjustFreeze"
                v-model:freeze="freezeDraft"
                class="shrink-0"
                :delaying-minutes="delayingMinutes"
                :extending-minutes="extendingMinutes"
                :freeze-saving="freezeSaving"
                :can-delay="canDelay"
                :can-extend="canExtend"
                :can-adjust-freeze="canAdjustFreeze"
                @delay-start="doDelayStart"
                @extend="doExtend"
                @save-freeze="saveFreezeTime"
              />

              <ContestToolCard v-if="canManage" :title="t('contests.tools.shortcuts')" class="hidden lg:flex lg:flex-1">
                <div class="grid grid-cols-2 gap-2">
                  <Button variant="outline" size="sm" class="justify-start" :disabled="actionsBusy" @click="openContest">
                    <ExternalLink class="size-3.5" />
                    {{ t('contests.tools.openContest') }}
                  </Button>
                  <Button variant="outline" size="sm" class="justify-start" :disabled="actionsBusy" @click="copyContestLink">
                    <Copy class="size-3.5" />
                    {{ t('contests.tools.copyLink') }}
                  </Button>
                  <Button variant="outline" size="sm" class="justify-start" :disabled="actionsBusy || !canViewRealBoard" @click="openPublicBoard">
                    <LayoutList class="size-3.5" />
                    {{ t('contests.tools.publicBoard') }}
                  </Button>
                  <Button variant="outline" size="sm" class="justify-start" :disabled="actionsBusy" @click="load">
                    <RotateCw class="size-3.5" :class="{ 'animate-spin': loading }" />
                    {{ t('action.refresh') }}
                  </Button>
                </div>
              </ContestToolCard>
            </div>
          </div>
        </TabsContent>
        <TabsContent v-if="canOpenRegistrations" value="registrations" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <ContestRegistrationsPanel :contest-id="contestId" :team-id="teamId" :show-identifier="contest.identifier_prompt != null" />
        </TabsContent>
        <TabsContent v-if="canOpenBoard" value="board" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <StandingsPanel
            :detail="contest"
            :team-id="teamId"
            :context-base="adminContextBase"
            :active="tab === 'board'"
            :refresh-token="refreshToken"
            :actions-busy="actionsBusy"
            force-reveal
            :show-me="false"
          >
            <template #board-mode>
              <Button variant="outline" :disabled="actionsBusy || !canUnfreeze" :aria-busy="unfreezing" @click="doUnfreeze">
                <PageActionLabel :loading="unfreezing">
                  <Snowflake class="size-4" />
                  {{ t('contests.detail.unfreeze') }}
                </PageActionLabel>
              </Button>
              <Button variant="outline" :disabled="actionsBusy || !canScrollboard" @click="openScrollboard">
                <MonitorPlay class="size-3.5" />
                {{ t('contests.tools.scrollboardOpen') }}
              </Button>
            </template>
          </StandingsPanel>
        </TabsContent>
        <TabsContent v-if="canOpenSubmissions" value="submissions" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <SubmissionsPanel
            :detail="contest"
            :team-id="teamId"
            :context-base="adminContextBase"
            :active="tab === 'submissions'"
            :refresh-scope="reloadContest"
          />
        </TabsContent>
        <TabsContent v-if="canOpenInvite" value="invite" class="mt-2.5 min-w-0">
          <ContestInviteLinkSettings
            :key="contestId"
            v-model:active="inviteLinkActive"
            :contest-id="contestId"
          />
        </TabsContent>
        <TabsContent v-if="canPreEdit" value="basic" class="mt-2.5 min-h-0 flex-1 lg:overflow-y-auto">
          <AdminContestBasicView :key="contestId" embedded :busy="loading" @update:saving="childSaving = $event" @saved="load" />
        </TabsContent>
        <TabsContent v-if="canPreEdit" value="problems" class="mt-2.5 flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto">
          <AdminContestArrangeView :key="contestId" embedded :busy="loading" @update:saving="childSaving = $event" @saved="load" />
        </TabsContent>
      </Tabs>
    </template>

    <div v-else class="list-empty text-[13px] text-muted-foreground">
      {{ t('common.loadFailed') }}
    </div>
  </WorkbenchShell>
</template>
