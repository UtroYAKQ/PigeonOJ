<script setup lang="ts">
/**
 * 题单详情 / 编排页（统一界面：后台题单详情、预设题单详情、团队 / 组织编排共用）：
 * 左栏 Markdown 说明，右栏题目列表。有编排权限时可就地拖动 / 增删并即时保存；
 * 无权限（如预设题单普通成员）时只读，点题目进入只读查看题目。
 * 后台查看组织题单时路由无 orgId，用 query.org 指定来源组织走组织端点。
 * 下线题单统一在外层题单列表操作，本页不再提供下线。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, Pencil, Plus } from '@lucide/vue'

import {
  addOrgProblemSetItem,
  getOrgProblemSet,
  moveOrgProblemSetItem,
  removeOrgProblemSetItem,
  searchOrgArrangeableProblems,
  updateOrgProblemSet,
} from '@/api/orgProblemSets'
import {
  addProblemSetItem,
  getProblemSet,
  moveProblemSetItem,
  removeProblemSetItem,
  updateProblemSet,
} from '@/api/problemSets'
import {
  addTeamProblemSetItem,
  getTeamProblemSet,
  moveTeamProblemSetItem,
  removeTeamProblemSetItem,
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
import { Card } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { message } from '@/utils/feedback'
import type { PageResult, ProblemSetDetail, ProblemSetItem, ProblemSummary } from '@/types'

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

const loading = ref(false)
const detail = ref<ProblemSetDetail | null>(null)
const pickerShow = ref(false)
const announcementOpen = ref(false)
const announcementText = ref('')
const savingAnnouncement = ref(false)
/** 题目列表分页（服务端分页；编排走增量接口） */
const problemPage = ref(1)
const problemPageSize = ref(20)
const saving = ref(false)
/** 串行保存链：连续拖拽 / 增删按序落库，避免响应错序覆盖 */
let saveChain: Promise<void> = Promise.resolve()

function parentPath(): string {
  if (teamId.value) return `/teams/${teamId.value}`
  if (orgId.value) return `/orgs/${orgId.value}?tab=sets`
  return '/admin/problem-sets'
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const query = { page: problemPage.value, page_size: problemPageSize.value }
    detail.value = await (teamId.value
      ? getTeamProblemSet(teamId.value, setId.value, query)
      : activeOrgId.value
        ? getOrgProblemSet(activeOrgId.value, setId.value, query)
        : getProblemSet(setId.value, query))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    router.push(parentPath())
  } finally {
    loading.value = false
  }
}

onMounted(load)

/** 串行保存链：增量接口按序落库；失败回滚到服务器权威状态 */
function enqueue(action: () => Promise<void>): void {
  saveChain = saveChain.then(async () => {
    saving.value = true
    try {
      await action()
      await load()
    } catch (error) {
      message.error(error instanceof Error ? error.message : t('common.saveFailed'))
      await load()
    } finally {
      saving.value = false
    }
  })
}

function lastPageFor(total: number): number {
  return Math.max(1, Math.ceil(total / problemPageSize.value))
}

/** 添加单题：服务端追加到末尾，并跳到该题所在页 */
function onPicked(problem: ProblemSummary): void {
  if (detail.value?.item_ids.includes(problem.id)) return
  const body = { problem_id: problem.id }
  const nextPage = lastPageFor((detail.value?.items_total ?? 0) + 1)
  enqueue(async () => {
    await (teamId.value
      ? addTeamProblemSetItem(teamId.value, setId.value, body)
      : activeOrgId.value
        ? addOrgProblemSetItem(activeOrgId.value, setId.value, body)
        : addProblemSetItem(setId.value, body))
    problemPage.value = nextPage
  })
}

/** 移除单题：服务端删除后回落有效页 */
function removeItem(row: ProblemSetItem): void {
  const remain = Math.max(0, (detail.value?.items_total ?? 1) - 1)
  const nextPage = Math.min(problemPage.value, lastPageFor(remain))
  enqueue(async () => {
    await (teamId.value
      ? removeTeamProblemSetItem(teamId.value, setId.value, row.problem_id)
      : activeOrgId.value
        ? removeOrgProblemSetItem(activeOrgId.value, setId.value, row.problem_id)
        : removeProblemSetItem(setId.value, row.problem_id))
    problemPage.value = nextPage
  })
}

/** 拖拽 / 上下移：本地索引换算为全局 0-based 位置，交给服务端重排 */
function reorderItems(from: number, to: number): void {
  if (!detail.value) return
  if (from === to || from < 0 || to < 0 || to >= detail.value.items.length) return
  const moved = detail.value.items[from]
  if (!moved) return
  const position = (problemPage.value - 1) * problemPageSize.value + to
  enqueue(async () => {
    await (teamId.value
      ? moveTeamProblemSetItem(teamId.value, setId.value, moved.problem_id, { position })
      : activeOrgId.value
        ? moveOrgProblemSetItem(activeOrgId.value, setId.value, moved.problem_id, { position })
        : moveProblemSetItem(setId.value, moved.problem_id, { position }))
  })
}

function moveItem(index: number, delta: number): void {
  const target = index + delta
  if (!detail.value || target < 0 || target >= detail.value.items.length) return
  reorderItems(index, target)
}

function onProblemPageChange(page: number): void {
  problemPage.value = page
  void load()
}

function onProblemPageSizeChange(pageSize: number): void {
  problemPageSize.value = pageSize
  problemPage.value = 1
  void load()
}

function goEdit(): void {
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
  })
}

const chosenIds = computed(
  () => new Set(detail.value?.item_ids ?? []),
)
/** 编排权限：题单管理者且未下线才可就地增删；否则只读浏览 */
const canArrange = computed(
  () => detail.value?.status === 'active' && detail.value?.can_manage === true,
)
/** 只读查看题目：预设题单 / 后台题单详情提供预览（团队题单编排页暂不提供） */
const canPreview = computed(() => !teamId.value && (!!activeOrgId.value || isAdminCtx.value))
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
</script>

<template>
  <WorkbenchShell>
    <template #title>
      <div class="flex flex-wrap items-center gap-2">
        <h1 class="truncate text-xl font-semibold leading-tight tracking-tight">
          {{ detail?.title ?? t('problemSets.detail.arrangeTitle') }}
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
      <Button v-if="detail && canEditMeta" variant="outline" size="sm" @click="goEdit">
        {{ t('problemSets.detail.edit') }}
      </Button>
      <RefreshButton :loading="loading" :label="t('action.refresh')" @click="load" />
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
          class="flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-4 py-2"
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

      <!-- 右框：题目列表（题目为主；有权限可就地编排，否则只读、点题预览） -->
      <Card class="flex min-h-[340px] flex-col overflow-hidden lg:min-h-0">
        <header
          class="flex shrink-0 items-center justify-between gap-2 border-b border-border/70 px-4 py-2"
        >
          <span class="flex items-center gap-2 text-[13px] font-semibold">
            {{ t('problemSets.detail.problems') }} · {{ detail.items_total }}

          </span>
          <Button v-if="canArrange" size="sm" @click="pickerShow = true">
            <Plus class="size-3.5" />
            {{ t('problemSets.form.pickAdd') }}
          </Button>
        </header>
        <div class="min-h-0 flex-1 overflow-auto">
          <ProblemSetArrangeTable
            :items="detail.items"
            :total="detail.items_total"
            :page="problemPage"
            :page-size="problemPageSize"
            :offset="(problemPage - 1) * problemPageSize"
            :loading="loading || saving"
            :disabled="!canArrange || saving"
            :previewable="canPreview"
            :empty-text="t('problemSets.detail.empty')"
            @move="moveItem"
            @remove="removeItem"
            @reorder="reorderItems"
            @preview="onPreview"
            @update:page="onProblemPageChange"
            @update:page-size="onProblemPageSizeChange"
          />
        </div>
      </Card>
    </div>

    <ProblemPicker
      v-model:show="pickerShow"
      :chosen-ids="chosenIds"
      :loader="teamId || activeOrgId ? loadArrangeable : undefined"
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
