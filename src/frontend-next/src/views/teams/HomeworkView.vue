<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { submissionScope } from '@/utils/submissionScope'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { homeworkApi, type HomeworkAttempt, type HomeworkDetail } from '@/api/homework'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Card } from '@/components/ui/card'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { submissionClock } from '@/composables/submissionClock'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import HomeworkAttemptsBrowser from './components/HomeworkAttemptsBrowser.vue'
import HomeworkHeader from './components/HomeworkHeader.vue'
import HomeworkOverviewPanel from './components/HomeworkOverviewPanel.vue'
import HomeworkProblemsPanel from './components/HomeworkProblemsPanel.vue'
import HomeworkRosterPanel from './components/HomeworkRosterPanel.vue'

type HomeworkTab = 'overview' | 'problems' | 'submissions' | 'roster'
const TAB_KEYS: HomeworkTab[] = ['overview', 'problems', 'submissions', 'roster']

function tabFromQuery(raw: unknown): HomeworkTab {
  const value = typeof raw === 'string' ? raw : ''
  return (TAB_KEYS as string[]).includes(value) ? (value as HomeworkTab) : 'overview'
}

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const teamId = computed(() => String(route.params.teamId))
const homeworkId = computed(() => String(route.params.homeworkId))
const contextBase = computed(() => route.path.replace(/\/$/, ''))
const api = computed(() => homeworkApi(teamId.value, homeworkId.value))

const task = ref<HomeworkDetail | null>(null)
useNavigationCrumbTitle(() => task.value?.title)
const loading = ref(true)
const nowTick = ref(Date.now())
const refreshToken = ref(0)

const requestedTab = tabFromQuery(route.query.tab)
const activeTab = ref<HomeworkTab>(requestedTab)
const mountedTabs = ref<Set<HomeworkTab>>(new Set<HomeworkTab>(['overview', requestedTab]))
watch(activeTab, (tab) => {
  mountedTabs.value.add(tab)
})

const mine = computed(() => task.value?.members.find((row) => row.user_id === userStore.user?.id))
const myId = computed(() => mine.value?.user_id ?? userStore.user?.id ?? '')
const scope = computed(() => (task.value ? submissionScope(task.value) : 'denied'))
const viewAll = computed(() => scope.value === 'all')

const tabs = computed<Array<{ key: HomeworkTab; label: string }>>(() => {
  const items: Array<{ key: HomeworkTab; label: string }> = [
    { key: 'overview', label: t('teams.hw.overview') },
    { key: 'problems', label: t('teams.hw.problems') },
  ]
  if (scope.value !== 'denied') {
    items.push({ key: 'submissions', label: t('teams.hw.attempts') })
  }
  if (task.value?.can_manage) {
    items.push({ key: 'roster', label: t('teams.hw.roster') })
  }
  return items
})

function clampTab(tab: HomeworkTab): HomeworkTab {
  if (tab === 'submissions' && scope.value === 'denied') return 'overview'
  return tab === 'roster' && !task.value?.can_manage ? 'overview' : tab
}

function syncTabToUrl(tab: HomeworkTab): void {
  const target = tab === 'overview' ? undefined : tab
  const current = typeof route.query.tab === 'string' ? route.query.tab : undefined
  if (current === target) return
  const query = { ...route.query }
  if (target) query.tab = target
  else delete query.tab
  void router.replace({ query })
}

function tabClass(tab: HomeworkTab, layout: string): string {
  return activeTab.value === tab ? layout : 'hidden'
}

function onTabChange(value: string | number): void {
  const next = value as HomeworkTab
  activeTab.value = next
  syncTabToUrl(next)
}

watch(
  () => route.query.tab,
  (raw) => {
    const next = tabFromQuery(raw)
    const applied = task.value ? clampTab(next) : next
    if (applied !== next) syncTabToUrl(applied)
    activeTab.value = applied
  },
)

let loadSeq = 0
let clockTimer: number | null = null
const clock = submissionClock()

let boundaryBusy = false
function syncBoundaries(): void {
  const current = task.value
  if (!boundaryBusy && current && clock.due(nowTick.value, current.starts_at, current.due_at)) {
    boundaryBusy = true
    void load(true).finally(() => { boundaryBusy = false })
  }
}

async function load(silent = false): Promise<void> {
  const seq = ++loadSeq
  loading.value = true
  try {
    const data = await api.value.detail()
    if (seq !== loadSeq) return
    clock.sync(data.server_now)
    nowTick.value = clock.now()
    task.value = data
    const next = clampTab(activeTab.value)
    if (next !== activeTab.value) activeTab.value = next
    syncTabToUrl(activeTab.value)
  } catch (error) {
    if (seq !== loadSeq) return
    if (!silent || !task.value) {
      message.error(error instanceof Error ? error.message : t('teams.hw.loadFailed'))
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

watch(
  api,
  () => {
    task.value = null
    void load()
  },
  { immediate: true },
)

function problemHref(problemId: string): string {
  return router.resolve(`${contextBase.value}/problems/${problemId}`).href
}

function openAttempt(attempt: HomeworkAttempt): void {
  void router.push(`${contextBase.value}/submissions/${attempt.id}`)
}

function refreshAll(): void {
  void load().then(() => {
    refreshToken.value += 1
  })
}

function onFocus(): void {
  if (task.value && !boundaryBusy) void load(true)
}

onMounted(() => {
  window.addEventListener('focus', onFocus)
  if (clockTimer !== null) return
  clockTimer = window.setInterval(() => {
    nowTick.value = clock.now()
    syncBoundaries()
  }, 1000)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', onFocus)
  if (clockTimer !== null) {
    window.clearInterval(clockTimer)
    clockTimer = null
  }
})
</script>

<template>
  <WorkbenchShell>
    <div class="flex min-h-0 flex-1 flex-col gap-3">
      <Card v-if="!task" class="grid flex-1 place-items-center">
        <div v-if="loading" class="w-full max-w-xl space-y-4 p-8">
          <div class="flex items-center gap-4">
            <div class="size-16 animate-pulse rounded-lg bg-muted" />
            <div class="flex-1 space-y-2">
              <div class="h-4 w-1/3 animate-pulse rounded bg-muted" />
              <div class="h-3 w-2/3 animate-pulse rounded bg-muted" />
              <div class="h-3 w-1/2 animate-pulse rounded bg-muted" />
            </div>
          </div>
        </div>
        <div v-else class="py-16">
          <ErrorState :message="t('teams.hw.loadFailed')" @retry="load()" />
        </div>
      </Card>

      <template v-else>
        <HomeworkHeader :task="task" :now="nowTick">
          <RefreshButton :loading="loading" :label="t('action.refresh')" @click="refreshAll" />
        </HomeworkHeader>

        <Tabs
          :model-value="activeTab"
          :unmount-on-hide="false"
          class="min-h-0 flex-1 gap-2"
          @update:model-value="onTabChange"
        >
          <TabsList class="max-w-full shrink-0 overflow-x-auto overflow-y-hidden">
            <TabsTrigger
              v-for="tab in tabs"
              :key="tab.key"
              :value="tab.key"
              class="px-3 text-[12.5px]"
            >
              {{ tab.label }}
            </TabsTrigger>
          </TabsList>

          <TabsContent
            v-if="mountedTabs.has('overview')"
            value="overview"
            :class="
              tabClass('overview', 'flex min-h-0 flex-col overflow-y-auto pr-1 lg:overflow-hidden')
            "
          >
            <HomeworkOverviewPanel :task="task" :mine="mine" />
          </TabsContent>

          <TabsContent
            v-if="mountedTabs.has('problems')"
            value="problems"
            :class="tabClass('problems', 'flex min-h-0 flex-col')"
          >
            <HomeworkProblemsPanel :task="task" :mine="mine" :now="nowTick" :problem-href="problemHref" />
          </TabsContent>

          <TabsContent
            v-if="scope !== 'denied' && mountedTabs.has('submissions')"
            value="submissions"
            :class="tabClass('submissions', 'flex min-h-0 flex-col')"
          >
            <HomeworkAttemptsBrowser
              :team-id="teamId"
              :homework-id="homeworkId"
              :user-id="myId"
              :view-all="viewAll"
              :problems="task.problems"
              :active="activeTab === 'submissions'"
              :refresh-token="refreshToken"
              :refresh-scope="() => load(true)"
              @open="openAttempt"
            />
          </TabsContent>

          <TabsContent
            v-if="task.can_manage && mountedTabs.has('roster')"
            value="roster"
            :class="tabClass('roster', 'flex min-h-0 flex-col')"
          >
            <HomeworkRosterPanel
              :team-id="teamId"
              :task="task"
              :active="activeTab === 'roster'"
            />
          </TabsContent>
        </Tabs>
      </template>
    </div>
  </WorkbenchShell>
</template>
