<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 题单详情 / 编排页（统一界面：后台题单详情、预设题单详情、团队 / 组织编排共用）：
 * 左栏 Markdown 说明，右栏题目列表。有编排权限时可拖拽 / 增删 / 重排，
 * 本地草稿即时呈现，点击「保存」一次性提交（按页批量编排），避免每步请求。
 * 无权限（如预设题单普通成员）时只读，点题目进入只读查看题目。
 * 后台查看组织题单时路由无 orgId，用 query.org 指定来源组织走组织端点。
 * 下线题单统一在外层题单列表操作，本页不再提供下线。
 */
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, Pencil, Plus } from '@lucide/vue'

import {
  arrangeOrgProblemSetItems,
  getOrgProblemSet,
  searchOrgArrangeableProblems,
  updateOrgProblemSet,
} from '@/api/orgProblemSets'
import {
  arrangeProblemSetItems,
  getProblemSet,
  updateProblemSet,
} from '@/api/problemSets'
import {
  arrangeTeamProblemSetItems,
  getTeamProblemSet,
  getTeam,
  searchTeamArrangeableProblems,
} from '@/api/teams'
import EmptyState from '@/components/common/EmptyState.vue'
import IconActionButton from '@/components/common/IconActionButton.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import ProblemPicker from '@/components/problemsets/ProblemPicker.vue'
import ProblemSetArrangeTable from '@/components/problemsets/ProblemSetArrangeTable.vue'
import ProblemSetVisibilityBadge from '@/components/problemsets/ProblemSetVisibilityBadge.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { Card } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { confirmDialog, message } from '@/utils/feedback'
import type {
  PageResult,
  ProblemSetDetail,
  ProblemSetItem,
  ProblemSetItemsArrangePayload,
  ProblemSummary,
} from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
/** 前台组织上下文（预设题单详情）：路由参数 orgId */
const orgId = computed(() => (route.params.orgId ? String(route.params.orgId) : null))
/** 后台查看组织题单：路由无 orgId，用 query.org 指定来源组织 */
const orgParam = computed(() => (typeof route.query.org === 'string' ? route.query.org : null))
const setId = computed(() => String(route.params.setId ?? route.params.id))
const isAdminCtx = computed(() => route.path.startsWith('/admin/'))
/** 当前题单真正归属组织（前台 params 或后台 query） */
const activeOrgId = computed(() => orgId.value ?? orgParam.value)

const loading = ref(true)
const detail = ref<ProblemSetDetail | null>(null)
useNavigationCrumbTitle(() => detail.value?.title)
const pickerShow = ref(false)
const announcementOpen = ref(false)
const announcementText = ref('')
const savingAnnouncement = ref(false)
/** 题目列表分页（服务端分页，固定每页 20 题；编排走按页批量接口） */
const PAGE_SIZE = 20
const problemPage = ref(1)
/** 本地草稿：当前页题目副本；null 表示未改动，直接渲染服务端快照 */
const draftItems = ref<ProblemSetItem[] | null>(null)
/** 本次草稿新增的题目 id（统一追加到题单末尾） */
const addedIds = ref<Set<string>>(new Set())
/** 本次草稿移除的题目 id */
const removedIds = ref<Set<string>>(new Set())
const saving = ref(false)
/** 竞态防护：慢加载不得覆盖新一次加载结果 */
let loadSeq = 0

function parentPath(): string {
  if (teamId.value) return `/teams/${teamId.value}`
  if (orgId.value) return `/orgs/${orgId.value}?tab=sets`
  return '/admin/problem-sets'
}

async function load(): Promise<void> {
  const seq = ++loadSeq
  loading.value = true
  try {
    const query = { page: problemPage.value, page_size: PAGE_SIZE }
    const data = await (teamId.value
      ? getTeamProblemSet(teamId.value, setId.value, query)
      : activeOrgId.value
        ? getOrgProblemSet(activeOrgId.value, setId.value, query)
        : getProblemSet(setId.value, query))
    if (seq !== loadSeq) return
    detail.value = data
  } catch (error) {
    if (seq !== loadSeq) return
    detail.value = null
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    router.push(parentPath())
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

const hasTeamOrganization = ref(false)
onMounted(() => {
  void load()
  if (teamId.value) {
    void getTeam(teamId.value).then((team) => { hasTeamOrganization.value = Boolean(team.org_id) }).catch(() => {})
  }
})

function lastPageFor(total: number): number {
  return Math.max(1, Math.ceil(total / PAGE_SIZE))
}

const displayItems = computed<ProblemSetItem[]>(
  () => draftItems.value ?? detail.value?.items ?? [],
)
/** 题目总数按本地草稿增减实时预览 */
const arrangeTotal = computed(() => {
  if (!detail.value) return 0
  return detail.value.items_total + addedIds.value.size - removedIds.value.size
})
const dirty = computed(() => {
  if (!detail.value) return false
  if (addedIds.value.size > 0 || removedIds.value.size > 0) return true
  const draft = draftItems.value
  if (!draft) return false
  const origin = detail.value.items
  if (draft.length !== origin.length) return true
  return draft.some((item, index) => item.problem_id !== origin[index]?.problem_id)
})

function ensureDraft(): void {
  if (!draftItems.value && detail.value) {
    draftItems.value = detail.value.items.map((item) => ({ ...item }))
  }
}

function resetDraft(): void {
  draftItems.value = null
  addedIds.value = new Set()
  removedIds.value = new Set()
}

function applyPaging(options: {
  nextPage?: number
  keepPage?: boolean
  appendedCount?: number
  nextTotal?: number
}): void {
  const total = options.nextTotal ?? detail.value?.items_total ?? 0
  const last = lastPageFor(total)
  let target = options.nextPage ?? problemPage.value
  if ((options.appendedCount ?? 0) > 0 && options.nextPage === undefined && !options.keepPage) {
    target = last
  }
  problemPage.value = Math.min(Math.max(1, target), last)
}

/** 统一保存：把当前页草稿（删除 / 重排 / 末尾追加）一次提交 */
async function persist(options: {
  nextPage?: number

  keepPage?: boolean
} = {}): Promise<boolean> {
  if (!canArrange.value || loading.value || saving.value || savingAnnouncement.value) return false
  if (!dirty.value) {
    applyPaging(options)
    await load()
    return true
  }
  saving.value = true
  const appendedCount = addedIds.value.size
  const nextTotal = arrangeTotal.value
  try {
    const body: ProblemSetItemsArrangePayload = {
      page: problemPage.value,
      page_size: PAGE_SIZE,
      removed_problem_ids: [...removedIds.value],
      appended_problem_ids: [...addedIds.value],
      ordered_problem_ids: displayItems.value.map((item) => item.problem_id),
    }
    await (teamId.value
      ? arrangeTeamProblemSetItems(teamId.value, setId.value, body)
      : activeOrgId.value
        ? arrangeOrgProblemSetItems(activeOrgId.value, setId.value, body)
        : arrangeProblemSetItems(setId.value, body))
    message.success(t('common.success'))
    resetDraft()
    applyPaging({ ...options, appendedCount, nextTotal })
    await load()
    return true
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
    return false
  } finally {
    saving.value = false
  }
}


async function refresh(): Promise<void> {
  if (loading.value || saving.value || savingAnnouncement.value) return
  if (dirty.value) {
    const ok = await confirmDialog({
      title: t('problemSets.detail.discardTitle'),
      content: t('problemSets.detail.discardContent'),
      positiveText: t('problemSets.detail.discard'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok) return
    resetDraft()
  }
  await load()
}

function toSetItem(problem: ProblemSummary): ProblemSetItem {
  return {
    problem_id: problem.id,
    title: problem.title,
    difficulty: problem.difficulty ?? null,
    time_limit_ms: problem.time_limit_ms,
    memory_limit_mb: problem.memory_limit_mb,
    solved: null,
    sort_order: 0,
  }
}

/** 添加单题：进入本地草稿并追加到题单末尾；当前位于末页且有空位时即时显示 */
function onPicked(problem: ProblemSummary): void {
  if (!detail.value) return
  if (detail.value.item_ids.includes(problem.id) || addedIds.value.has(problem.id)) return
  const totalBefore = arrangeTotal.value
  ensureDraft()
  addedIds.value.add(problem.id)
  const isLastPage = problemPage.value >= lastPageFor(totalBefore)
  const hasRoom = (draftItems.value?.length ?? 0) < PAGE_SIZE
  if (isLastPage && hasRoom) draftItems.value!.push(toSetItem(problem))
}

/** 移除单题：本地草稿即时移除，保存时统一落库 */
function removeItem(row: ProblemSetItem): void {
  ensureDraft()
  if (addedIds.value.has(row.problem_id)) addedIds.value.delete(row.problem_id)
  else removedIds.value.add(row.problem_id)
  draftItems.value = (draftItems.value ?? []).filter(
    (item) => item.problem_id !== row.problem_id,
  )
}

/** 拖拽 / 上下移：只调整当前页本地顺序，保存时按页落位 */
function reorderItems(from: number, to: number): void {
  ensureDraft()
  const list = draftItems.value
  if (!list) return
  if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return
  const [moved] = list.splice(from, 1)
  if (!moved) return
  list.splice(to, 0, moved)
  draftItems.value = [...list]
}

function moveItem(index: number, delta: number): void {
  reorderItems(index, index + delta)
}

async function onProblemPageChange(page: number): Promise<void> {
  if (saving.value) return
  if (dirty.value) {
    await persist({ nextPage: page })
    return
  }
  problemPage.value = Math.min(page, lastPageFor(detail.value?.items_total ?? 0))
  await load()
}


function goEdit(): void {
  if (!canEditMeta.value || loading.value || saving.value || savingAnnouncement.value) return
  router.push(`/admin/problem-sets/${setId.value}/edit`)
}

/** 是否可编辑题单说明 / 公告：题单管理者且非团队题单（团队题单无更新接口） */
const canEditAnnouncement = computed(() => !!detail.value?.can_manage && !detail.value?.team_id)

function openAnnouncement(): void {
  announcementText.value = detail.value?.description ?? ''
  announcementOpen.value = true
}

async function saveAnnouncement(): Promise<void> {
  if (!detail.value || savingAnnouncement.value) return
  savingAnnouncement.value = true
  try {
    const body = { description: announcementText.value }
    await (activeOrgId.value
      ? updateOrgProblemSet(activeOrgId.value, setId.value, body)
      : updateProblemSet(setId.value, body))
    message.success(t('common.success'))
    announcementOpen.value = false
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    savingAnnouncement.value = false
  }
}

async function loadArrangeable(query: {
  page: number
  page_size: number
  keyword?: string
  org_only?: boolean
}): Promise<PageResult<ProblemSummary>> {
  if (activeOrgId.value) {
    return searchOrgArrangeableProblems(activeOrgId.value, {
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword,
    })
  }
  return searchTeamArrangeableProblems(teamId.value!, {
    page: query.page,
    page_size: query.page_size,
    keyword: query.keyword,
    org_only: query.org_only,
  })
}

const chosenIds = computed(
  () => new Set([...(detail.value?.item_ids ?? []), ...addedIds.value]),
)
/** 编排权限：题单管理者且未下线才可就地增删；否则只读浏览 */
const canArrange = computed(
  () => detail.value?.status === 'active' && detail.value?.can_manage === true,
)
/** 只读查看题目：预设题单 / 后台题单详情提供预览（团队题单编排页暂不提供） */
const canPreview = computed(() => !teamId.value && (!!activeOrgId.value || isAdminCtx.value))
/** 新增题目保存后才有题单归属，草稿阶段不提供预览 */
function canPreviewItem(item: ProblemSetItem): boolean {
  return canPreview.value && !addedIds.value.has(item.problem_id)
}
/** 仅全站题单在后台可编辑元信息；团队 / 组织题单走各自上下文 */
const canEditMeta = computed(
  () => !!detail.value?.can_manage && !detail.value?.team_id && !detail.value?.org_id,
)

function onPreview(item: ProblemSetItem): void {
  const scope = item.org_id ? 'org' : 'global'
  if (orgId.value) {
    void router.push(
      `/orgs/${orgId.value}/sets/${setId.value}/problems/${item.problem_id}/preview?scope=${scope}`,
    )
    return
  }
  const orgQuery = scope === 'org' && activeOrgId.value ? `&org=${activeOrgId.value}` : ''
  void router.push(
    `/admin/problem-sets/${setId.value}/problems/${item.problem_id}/preview?scope=${scope}${orgQuery}`,
  )
}

onBeforeRouteLeave(async () => {
  if (!dirty.value || saving.value) return true
  return await confirmDialog({
    title: t('problemSets.detail.leaveTitle'),
    content: t('problemSets.detail.leaveContent'),
    positiveText: t('problemSets.detail.leave'),
    negativeText: t('action.cancel'),
    danger: true,
  })
})
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <div class="flex flex-wrap items-center gap-2">
        <h1 class="min-w-0 text-xl font-semibold leading-tight tracking-tight">
          <OverflowText :text="detail?.title ?? t('problemSets.detail.arrangeTitle')" />
        </h1>
        <ProblemSetVisibilityBadge v-if="detail" :visibility="detail.visibility" />
        <ToneBadge
          v-if="detail?.status === 'archived'"
          tone="warning"
          :label="t('problemSets.detail.archived')"
        />
      </div>
    </template>

    <template #actions>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <RefreshButton :loading="loading" :disabled="loading || saving || savingAnnouncement" :label="t('action.refresh')" @click="refresh" />
        <Skeleton v-if="loading && !detail" aria-hidden="true" class="h-9 w-14" />
        <Button v-if="canEditMeta" variant="outline" :disabled="loading || saving || savingAnnouncement" @click="goEdit">
          {{ t('problemSets.detail.edit') }}
        </Button>
        <Button
          v-if="detail?.can_manage"
          :disabled="!canArrange || loading || saving || savingAnnouncement || !dirty"
          :aria-busy="saving"
          @click="persist()"
        >
          <PageActionLabel :loading="saving">{{ t('action.save') }}</PageActionLabel>
        </Button>
      </div>
    </template>

    <div v-if="loading && !detail" class="grid min-h-0 flex-1 place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div
      v-else-if="detail"
      class="grid min-h-0 flex-1 gap-4 overflow-y-auto lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)] lg:overflow-hidden"
    >
      <!-- 左框：题单说明（内部滚动） -->
      <Card class="flex min-h-[280px] flex-col overflow-hidden lg:min-h-0">
        <header
          class="flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-4 py-2.5"
        >
          <span class="text-[13px] font-semibold">{{ t('problemSets.list.descLabel') }}</span>
          <IconActionButton
            v-if="canEditAnnouncement"
            :icon="Pencil"
            :label="t('problemSets.detail.editDescription')"
            @click="openAnnouncement"
          />
        </header>
        <div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
          <MarkdownView v-if="detail.description" :source="detail.description" />
          <div v-else class="flex h-full min-h-[220px] items-center justify-center">
            <EmptyState :text="t('problemSets.detail.noDescription')" />
          </div>
        </div>
      </Card>

      <!-- 右框：题目列表（题目为主；有权限草稿编排，否则只读、点题预览） -->
      <Card class="flex min-h-[360px] flex-col overflow-hidden lg:min-h-0">
        <header
          class="flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-4 py-2.5"
        >
          <div class="flex min-w-0 items-center gap-2">
            <span class="text-[13px] font-semibold">{{ t('problemSets.detail.problems') }}</span>

            <span
              v-if="dirty"
              class="hidden shrink-0 text-[12px] text-warning min-[520px]:inline"
            >
              {{ t('problemSets.detail.unsaved') }}
            </span>
          </div>
          <Button
            v-if="canArrange"
            size="sm"
            variant="outline"
            :disabled="saving"
            @click="pickerShow = true"
          >
            <Plus class="size-3.5" />
            {{ t('problemSets.form.pickAdd') }}
          </Button>
        </header>
        <div class="flex min-h-0 flex-1 flex-col">
          <ProblemSetArrangeTable
            :items="displayItems"
            :total="arrangeTotal"
            :page="problemPage"
            :offset="(problemPage - 1) * PAGE_SIZE"
            :loading="loading"
            :disabled="!canArrange || saving"
            :previewable="canPreviewItem"
            :empty-text="t('problemSets.detail.empty')"
            @move="moveItem"
            @remove="removeItem"
            @reorder="reorderItems"
            @preview="onPreview"
            @update:page="onProblemPageChange"
          />
        </div>
      </Card>
    </div>

    <ProblemPicker
      v-model:show="pickerShow"
      :chosen-ids="chosenIds"
      :loader="teamId || activeOrgId ? loadArrangeable : undefined"
      :organization-filter="hasTeamOrganization"
      @add="onPicked"
    />

    <Dialog v-model:open="announcementOpen">
      <DialogContent class="max-h-[86vh] overflow-y-auto sm:max-w-[760px]">
        <DialogHeader>
          <DialogTitle>{{ t('problemSets.detail.editDescription') }}</DialogTitle>
          <DialogDescription>{{ t('problemSets.form.descHint') }}</DialogDescription>
        </DialogHeader>
        <MarkdownEditor
          v-model="announcementText"
          min-height="320px"
          :placeholder="t('problemSets.form.descPlaceholder')"
        />
        <DialogFooter class="gap-2">
          <Button
            variant="outline"
            size="sm"
            :disabled="savingAnnouncement"
            @click="announcementOpen = false"
          >
            {{ t('action.cancel') }}
          </Button>
          <Button size="sm" :disabled="savingAnnouncement" @click="saveAnnouncement">
            <Loader2 v-if="savingAnnouncement" class="size-3.5 animate-spin" />
            {{ t('action.save') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </WorkbenchShell>
</template>