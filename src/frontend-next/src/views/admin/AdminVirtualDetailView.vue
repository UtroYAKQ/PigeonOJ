<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { TooltipHint } from '@/components/ui/tooltip'
import { computed, h, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { adminVirtualDetail, adminVirtualSubmissions, type AdminVirtualDetail } from '@/api/virtual'
import ErrorState from '@/components/common/ErrorState.vue'
import PaginatedTable from '@/components/common/PaginatedTable.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SearchFilterBar from '@/components/common/SearchFilterBar.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import type { AppTableColumn } from '@/components/common/table-types'
import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatDateTime } from '@/utils/format'
import StandingsPanel from '@/views/contests/components/StandingsPanel.vue'
import SubmissionsPanel from '@/views/contests/components/SubmissionsPanel.vue'

type Participant = AdminVirtualDetail['participants'][number]
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const tab = computed(() =>
  route.query.tab === 'board' || route.query.tab === 'submissions'
    ? route.query.tab
    : 'participants',
)
const session = ref<AdminVirtualDetail | null>(null)
useNavigationCrumbTitle(() => session.value?.title)
const loading = ref(false)
const failure = ref('')
const draft = ref('')
const keyword = ref('')
const page = ref(1)
const pageSize = 20
let request = 0
async function load(): Promise<void> {
  const seq = ++request
  loading.value = true
  failure.value = ''
  try {
    const data = await adminVirtualDetail(String(route.params.sessionId))
    if (seq === request) session.value = data
  } catch (error) {
    if (seq !== request) return
    session.value = null
    failure.value = error instanceof Error ? error.message : t('common.loadFailed')
  } finally {
    if (seq === request) loading.value = false
  }
}
watch(
  () => route.params.sessionId,
  (id) => {
    if (!id) return
    session.value = null
    draft.value = ''
    search()
    void load()
  },
  { immediate: true },
)

function changeTab(value: string | number): void {
  void router.replace({
    query: { ...route.query, tab: value === 'participants' ? undefined : value },
  })
}
function search(): void {
  keyword.value = draft.value.trim().toLowerCase()
  page.value = 1
}
const members = computed(
  () =>
    session.value?.participants.filter((row) =>
      row.nickname.toLowerCase().includes(keyword.value),
    ) ?? [],
)
const visible = computed(() =>
  members.value.slice((page.value - 1) * pageSize, page.value * pageSize),
)
const columns = computed<AppTableColumn<Participant>[]>(() => [
  {
    key: 'index',
    title: '#',
    width: '68px',
    cellClass: 'tabular-nums text-muted-foreground',
    cell: (_, i) => (page.value - 1) * pageSize + i + 1,
  },
  {
    key: 'nickname',
    title: t('teams.members.user'),
    cell: (row) =>
      h('div', { class: 'flex items-center gap-2' }, [
        h(UserProfileLink, { userId: row.user_id, nickname: row.nickname }),
        row.user_id === session.value?.creator_id
          ? h('span', { class: 'text-xs text-muted-foreground' }, t('admin.teams.creator'))
          : null,
      ]),
  },
  {
    key: 'joined_at',
    title: t('teams.members.joinedAt'),
    width: '184px',
    cell: (row) => formatDateTime(row.joined_at),
    cellClass: 'tabular-nums text-muted-foreground',
  },
])
const panelDetail = computed(
  () =>
    session.value && {
      id: session.value.contest_id,
      can_manage: true,
      can_view_problems: true,
      board_frozen: false,
      status: session.value.status,
      end_time: session.value.finished_at || session.value.end_time,
      problems: session.value.problems,
      rule_type: session.value.rule_type,
      submissions_scope: 'all' as const,
    },
)
</script>

<template>
  <WorkbenchShell :title="session?.title || t('admin.virtual.detail')">
    <template v-if="session && tab === 'participants'" #actions>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
    </template>
    <template v-if="session && panelDetail">
      <div
        class="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-muted-foreground"
      >
        <ContestStatusBadge :status="session.status" />
        <span>
          {{ t('admin.virtual.session') }} ·
          <TooltipHint :text="session.id">
            <span tabindex="0" class="select-all font-mono">{{ session.id.slice(0, 8) }}</span>
          </TooltipHint>
        </span>
        <span
          >{{ session.team_name || t('contests.list.typePublic') }} · {{ session.rule_type }}</span
        >
        <span>{{ t('admin.teams.creator') }} · {{ session.creator_nickname }}</span>
        <span class="tabular-nums"
          >{{ formatDateTime(session.start_time) }} –
          {{ formatDateTime(session.finished_at || session.end_time) }}</span
        >
      </div>
      <Tabs :model-value="tab" class="flex min-h-0 flex-1 flex-col" @update:model-value="changeTab">
        <TabsList class="self-start">
          <TabsTrigger value="participants">{{ t('admin.virtual.participants') }}</TabsTrigger>
          <TabsTrigger value="board">{{ t('contests.tools.realBoard') }}</TabsTrigger>
          <TabsTrigger value="submissions">{{ t('contests.detail.tabSubmissions') }}</TabsTrigger>
        </TabsList>
        <TabsContent value="participants" class="mt-2.5 flex min-h-0 flex-1 flex-col gap-2.5">
          <SearchFilterBar
            v-model:keyword="draft"
            :placeholder="t('teams.members.search')"
            @search="search"
            @reset="search"
          />
          <PaginatedTable
            :columns="columns"
            :data="visible"
            :row-key="(row) => row.user_id"
            :total="members.length"
            :page="page"
            :page-size="pageSize"
            @update:page="page = $event"
          >
            <template #pager-left>{{
              t('teams.pane.memberTotal', { count: members.length })
            }}</template>
          </PaginatedTable>
        </TabsContent>
        <TabsContent value="board" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <StandingsPanel
            :detail="panelDetail"
            :team-id="session.team_id"
            :context-base="route.path"
            :active="tab === 'board'"
            :refresh-token="0"
            force-reveal
            :show-me="false"
            :virtual-board="session.board"
            @refresh="load"
          />
        </TabsContent>
        <TabsContent value="submissions" class="mt-2.5 flex min-h-0 flex-1 flex-col">
          <SubmissionsPanel
            :detail="panelDetail"
            :team-id="session.team_id"
            :context-base="route.path"
            :active="tab === 'submissions'"
            :load-virtual-records="adminVirtualSubmissions.bind(null, session.id)"
            :record-path="
              (row) => `/admin/submissions/problems/${row.problem_id}/submissions/${row.id}`
            "
          />
        </TabsContent>
      </Tabs>
    </template>
    <ErrorState v-else-if="failure" :message="failure" @retry="load" />
    <div v-else class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>
  </WorkbenchShell>
</template>
