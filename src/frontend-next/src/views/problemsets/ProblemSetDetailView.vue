<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import OverflowText from '@/components/common/OverflowText.vue'
/**
 * 题单详情 / 刷题页（前台浏览）：标题区 + tabs（信息 / 题目列表；
 * 团队题单额外提供排行榜与提交记录，后者仅团队管理者可见）。
 * 同一组件被团队 / 组织上下文复用：按 route.params.teamId / orgId 分派端点，
 * 题内跳转与面包屑均留在本上下文（frontend.md 路由上下文隔离）。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Translation, useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { getOrgProblemSet } from '@/api/orgProblemSets'
import { getProblemSet } from '@/api/problemSets'
import { getTeamProblemSet } from '@/api/teams'
import ErrorState from '@/components/common/ErrorState.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { Card } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import ProblemSetOverview from '@/components/problemsets/ProblemSetOverview.vue'
import ProblemSetProblemsTable from '@/components/problemsets/ProblemSetProblemsTable.vue'
import TeamProblemSetBoardPanel from '@/components/problemsets/TeamProblemSetBoardPanel.vue'
import TeamProblemSetSubmissionsPanel from '@/components/problemsets/TeamProblemSetSubmissionsPanel.vue'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { ProblemSetDetail, ProblemSetItem } from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const loading = ref(false)
const detail = ref<ProblemSetDetail | null>(null)
useNavigationCrumbTitle(() => detail.value?.title)
/** 题目列表分页（题目 tab 与服务端详情共用） */
const problemPage = ref(1)
const problemPageSize = ref(20)
type DetailTab = 'info' | 'problems' | 'board' | 'submissions'
const DETAIL_TAB_KEYS: DetailTab[] = ['info', 'problems', 'board', 'submissions']

function tabFromQuery(raw: unknown): DetailTab {
  const value = typeof raw === 'string' ? raw : ''
  return (DETAIL_TAB_KEYS as string[]).includes(value) ? (value as DetailTab) : 'info'
}

const activeTab = ref<DetailTab>(tabFromQuery(route.query.tab))

/** 上下文取参：团队 / 组织上下文读各自端点，否则题单统一入口 */
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
const orgId = computed(() => (route.params.orgId ? String(route.params.orgId) : null))
const setId = computed(() => String(route.params.setId ?? route.params.id ?? ''))

/** 团队题单才有的模块：排行榜全体成员可见，提交记录仅团队管理者可见 */
const isTeamSet = computed(() => teamId.value !== null)
const canManageTeamSet = computed(() => isTeamSet.value && detail.value?.can_manage === true)

function openArrangement(): void {
  if (!teamId.value || !canManageTeamSet.value || detail.value?.status !== 'active' || loading.value) return
  void router.push({ name: 'team-set-arrange', params: { teamId: teamId.value, setId: setId.value } })
}

/** 不可见 tab 回落：非团队题单无排行榜，非管理者无提交记录 */
function clampTab(tab: DetailTab): DetailTab {
  if (tab === 'board' && !isTeamSet.value) return 'info'
  if (tab === 'submissions' && !canManageTeamSet.value) return 'info'
  return tab
}

/** tab 与 URL query 同步：默认信息 tab 不写 query；切换与权限回落都用 replace，避免历史栈堆积 */
function syncTabToUrl(tab: DetailTab): void {
  const target = tab === 'info' ? undefined : tab
  const current = typeof route.query.tab === 'string' ? route.query.tab : undefined
  if (current === target) return
  const query = { ...route.query }
  if (target) query.tab = target
  else delete query.tab
  void router.replace({ query })
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const query = { page: problemPage.value, page_size: problemPageSize.value }
    detail.value = await (teamId.value
      ? getTeamProblemSet(teamId.value, setId.value, query)
      : orgId.value
        ? getOrgProblemSet(orgId.value, setId.value, query)
        : getProblemSet(setId.value, query))
    const next = clampTab(activeTab.value)
    if (next !== activeTab.value) activeTab.value = next
    syncTabToUrl(activeTab.value)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(load)


/** 完成进度：当前用户 AC 题数 / 题单题数（后端按全量统计，匿名=0） */
const solvedCount = computed(() => detail.value?.solved_count ?? 0)
const totalCount = computed(
  () => detail.value?.items_total ?? detail.value?.items.length ?? 0,
)
const progressPercent = computed(() =>
  totalCount.value ? Math.round((solvedCount.value / totalCount.value) * 100) : 0,
)

function onProblemsPageChange(page: number): void {
  problemPage.value = page
  void load()
}

function onProblemsPageSizeChange(pageSize: number): void {
  problemPageSize.value = pageSize
  problemPage.value = 1
  void load()
}

function onTabChange(value: unknown): void {
  const next = String(value)
  if (next === 'problems') {
    activeTab.value = 'problems'
    syncTabToUrl('problems')
    return
  }
  if (next === 'board' && isTeamSet.value) {
    activeTab.value = 'board'
    syncTabToUrl('board')
    return
  }
  if (next === 'submissions' && canManageTeamSet.value) {
    activeTab.value = 'submissions'
    syncTabToUrl('submissions')
    return
  }
  activeTab.value = 'info'
  syncTabToUrl('info')
}

// 浏览器前进 / 后退或深链切换 tab 时，以 URL query 为准（不可见 tab 回落信息）
watch(
  () => route.query.tab,
  (raw) => {
    const next = clampTab(tabFromQuery(raw))
    if (next !== activeTab.value) activeTab.value = next
  },
)

/** 题内跳转不跳出上下文：团队走团队题单，组织按题目归属走组织题库 / 题库 */
function problemHref(item: ProblemSetItem): string | undefined {
  if (!detail.value || item.can_open === false) return
  const pid = item.problem_id
  const path = orgId.value
    ? item.org_id
      ? `/orgs/${orgId.value}/problems/${pid}`
      : `/problems/${pid}`
    : teamId.value
      ? `/teams/${teamId.value}/sets/${detail.value.id}/problems/${pid}`
      : `/problem-sets/${detail.value.id}/problems/${pid}`
  return router.resolve(path).href
}
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <div class="flex flex-wrap items-center gap-2">
        <h1 class="text-xl font-semibold leading-tight tracking-tight"><OverflowText :text="detail?.title ?? t('problemSets.detail.title')" /></h1>
        <ToneBadge
          v-if="detail?.source_org_name"
          tone="primary"
          :label="t('problemSets.detail.sourceOrg', { name: detail.source_org_name })"
        />
        <ToneBadge
          v-if="detail?.status === 'archived'"
          tone="warning"
          :label="t('problemSets.detail.archived')"
        />
      </div>
      <p v-if="detail" class="mt-1 text-[12.5px] text-muted-foreground">
        <Translation keypath="problemSets.detail.ownerLabel" tag="span">
          <template #name>
            <UserProfileLink
              v-if="detail.owner_name"
              :user-id="detail.owner_id"
              :nickname="detail.owner_name"
            />
            <span v-else>--</span>
          </template>
        </Translation>
        <span class="mx-1.5">·</span>
        {{ formatDateTime(detail.created_at) }}
      </p>
    </template>

    <template #actions>
      <Button
        v-if="canManageTeamSet"
        variant="outline"
        :disabled="loading || detail?.status !== 'active'"
        @click="openArrangement"
      >
        {{ t('problemSets.detail.arrangeTitle') }}
      </Button>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
    </template>

    <div v-if="loading && !detail" class="grid min-h-0 flex-1 place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <Card
      v-else-if="!detail"
      class="grid min-h-0 flex-1 place-items-center"
    >
      <ErrorState :message="t('common.loadFailed')" @retry="load" />
    </Card>

    <Tabs
      v-else-if="detail"
      :model-value="activeTab"
      class="min-h-0 flex-1 gap-3"
      @update:model-value="onTabChange"
    >
      <TabsList class="shrink-0">
        <TabsTrigger value="info" class="px-3 text-[12px]">
          {{ t('problemSets.detail.tabInfo') }}
        </TabsTrigger>
        <TabsTrigger value="problems" class="px-3 text-[12px]">
          {{ t('problemSets.detail.problems') }}
        </TabsTrigger>
        <TabsTrigger v-if="isTeamSet" value="board" class="px-3 text-[12px]">
          {{ t('problemSets.board.tab') }}
        </TabsTrigger>
        <TabsTrigger v-if="canManageTeamSet" value="submissions" class="px-3 text-[12px]">
          {{ t('problemSets.submissions.tab') }}
        </TabsTrigger>
      </TabsList>

      <TabsContent value="info" class="flex min-h-0 flex-col">
        <ProblemSetOverview
          :detail="detail"
          :solved="solvedCount"
          :total="totalCount"
          :percent="progressPercent"
        />
      </TabsContent>

      <TabsContent value="problems" class="flex min-h-0 flex-col pb-1">
        <ProblemSetProblemsTable
          :items="detail.items"
          :show-team-stats="isTeamSet"
          :total="totalCount"
          :page="problemPage"
          :page-size="problemPageSize"
          :offset="(problemPage - 1) * problemPageSize"
          :loading="loading"
          :empty-text="t('problemSets.detail.empty')"
          @update:page="onProblemsPageChange"
          @update:page-size="onProblemsPageSizeChange"
          :problem-href="problemHref"
        />
      </TabsContent>

      <TabsContent v-if="isTeamSet" value="board" class="flex min-h-0 flex-col pb-1">
        <TeamProblemSetBoardPanel
          :team-id="teamId!"
          :set-id="setId"
          :active="activeTab === 'board'"
        />
      </TabsContent>

      <TabsContent
        v-if="canManageTeamSet"
        value="submissions"
        class="flex min-h-0 flex-col pb-1"
      >
        <TeamProblemSetSubmissionsPanel
          :team-id="teamId!"
          :set-id="setId"
          :problems="detail.items"
          :active="activeTab === 'submissions'"
        />
      </TabsContent>
    </Tabs>
  </WorkbenchShell>
</template>
