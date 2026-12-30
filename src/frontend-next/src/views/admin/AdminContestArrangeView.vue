<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { useRowReorder } from '@/composables/useRowReorder'
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, onMounted, ref, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useDebounceFn } from '@vueuse/core'
import { ArrowDown, ArrowUp, GripVertical, Plus, Search, Trash } from '@lucide/vue'

import { getContest, searchContestProblems, updateContest } from '@/api/contests'
import { getTeam, getTeamContest, searchTeamContestProblems, updateTeamContest } from '@/api/teams'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import LineList from '@/components/common/LineList.vue'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { message } from '@/utils/feedback'
import type { ContestProblemItem } from '@/types'

interface PoolCandidate {
  problem_id: string
  title: string
  difficulty: number | null
}

const props = defineProps<{ embedded?: boolean; busy?: boolean }>()
const emit = defineEmits<{ saved: []; 'update:saving': [value: boolean] }>()

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const contestId = computed(() => String(route.params.cid))
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
const listPath = computed(() => (teamId.value ? `/teams/${teamId.value}` : '/admin/contests'))
const basicPath = computed(() =>
  teamId.value
    ? `/teams/${teamId.value}/contests/${contestId.value}/edit/basic`
    : `/admin/contests/${contestId.value}/edit/basic`,
)

const loading = ref(true)
const saving = ref(false)
const canManage = ref(false)
const stageEditable = ref(false)
const loadFailed = ref(false)
const canEdit = computed(() => canManage.value && stageEditable.value && !loading.value && !saving.value && !props.busy && !loadFailed.value)
watch(saving, (value) => emit('update:saving', value), { flush: 'sync' })
const contestTitle = ref('')
useNavigationCrumbTitle(() => contestTitle.value)
/** IOI 赛制才需要逐题分值（ACM 全部测试点通过才有分，无单题分值概念） */
const isIOI = ref(false)
const draftProblems = ref<ContestProblemItem[]>([])
const baseline = ref('')
const payload = computed(() => ({
  problems: draftProblems.value.map((item) => ({
    problem_id: item.problem_id,
    score: item.score,
  })),
}))
const canSave = computed(() => canEdit.value && (!props.embedded || JSON.stringify(payload.value) !== baseline.value))

const poolKeyword = ref('')
const hasTeamOrganization = ref(false)
const orgOnly = ref(false)
const orgFilterId = useId()
let poolSeq = 0
const poolLoading = ref(false)
const poolOptions = ref<PoolCandidate[]>([])
const poolPage = ref(1)
const poolPageSize = ref(20)
const poolTotal = ref(0)

function contestDetail() {
  return teamId.value ? getTeamContest(teamId.value, contestId.value) : getContest(contestId.value)
}

onMounted(async () => {
  if (teamId.value) {
    void getTeam(teamId.value).then((team) => { hasTeamOrganization.value = Boolean(team.org_id) }).catch(() => {})
  }
  try {
    const detail = await contestDetail()
    canManage.value = detail.can_manage
    stageEditable.value = detail.status === 'scheduled'
    contestTitle.value = detail.title
    isIOI.value = detail.rule_type === 'IOI'
    draftProblems.value = detail.problems.map((item) => ({ ...item }))
    baseline.value = JSON.stringify(payload.value)
  } catch (error) {
    loadFailed.value = true
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.push(listPath.value)
    return
  } finally {
    loading.value = false
  }
  if (canEdit.value) void searchPool('')
})

async function searchPool(keyword: string, page = 1): Promise<void> {
  if (!canEdit.value) return
  const seq = ++poolSeq
  poolPage.value = page
  poolLoading.value = true
  try {
    // 编排专属搜索：公开题 + 本人私有题（已发布），排除已在列表中的
    const query = { page, page_size: poolPageSize.value, keyword: keyword || undefined }
    const result = await (teamId.value
      ? searchTeamContestProblems(teamId.value, contestId.value, { ...query, ...(orgOnly.value ? { org_only: true } : {}) })
      : searchContestProblems(contestId.value, query))
    if (seq !== poolSeq) return
    const chosen = new Set(draftProblems.value.map((item) => item.problem_id))
    poolOptions.value = result.items
      .filter((item) => !chosen.has(item.problem_id))
      .map((item) => ({
        problem_id: item.problem_id,
        title: item.title,
        difficulty: item.difficulty ?? null,
      }))
    poolTotal.value = result.total
  } catch {
    if (seq !== poolSeq) return
    poolOptions.value = []
    poolTotal.value = 0
  } finally {
    if (seq === poolSeq) poolLoading.value = false
  }
}

function toggleOrganization(value: boolean | "indeterminate"): void {
  orgOnly.value = value === true
  poolOptions.value = []
  poolTotal.value = 0
  void searchPool(poolKeyword.value, 1)
}

function changePoolPage(value: number): void {
  if (value === poolPage.value) return
  void searchPool(poolKeyword.value, value)
}

function changePoolPageSize(value: number): void {
  poolPageSize.value = value
  void searchPool(poolKeyword.value, 1)
}

const debouncedPoolSearch = useDebounceFn(() => {
  void searchPool(poolKeyword.value)
}, 300)

watch(poolKeyword, () => {
  debouncedPoolSearch()
})

function addFromPool(item: PoolCandidate): void {
  if (!canEdit.value) return
  draftProblems.value.push({
    problem_id: item.problem_id,
    letter: null,
    // IOI 未填分值默认 100（后端 _replace_problems 同款兜底，docs/contracts.md §9）
    score: isIOI.value ? 100 : 0,
    sort_order: draftProblems.value.length,
    title: item.title,
    difficulty: item.difficulty,
  })
  poolOptions.value = poolOptions.value.filter((option) => option.problem_id !== item.problem_id)
}

function removeDraft(item: ContestProblemItem): void {
  if (!canEdit.value) return
  draftProblems.value = draftProblems.value.filter((row) => row.problem_id !== item.problem_id)
  // 移出后立即可在候选中重新选回（旧实现需重新搜索才能看到）
  void searchPool(poolKeyword.value)
}

const { dragIndex, overIndex, resetDrag, onDragStart, onDragOver, onDrop } = useRowReorder(
  () => !canEdit.value,
  (from, to) => moveDraft(from, to - from),
)

function previewTarget(problemId: string) {
  return teamId.value
    ? { name: 'team-contest-arrange-preview', params: { teamId: teamId.value, cid: contestId.value, problemId } }
    : {
        name: 'admin-contest-arrange-preview',
        params: { cid: contestId.value, problemId },
        query: props.embedded ? undefined : { from: 'wizard' },
      }
}

function moveDraft(index: number, delta: number): void {
  if (!canEdit.value) return
  const target = index + delta
  if (target < 0 || target >= draftProblems.value.length) return
  const items = [...draftProblems.value]
  items.splice(target, 0, items.splice(index, 1)[0]!)
  draftProblems.value = items.map((item, order) => ({ ...item, sort_order: order }))
}

function letter(index: number): string {
  return String.fromCharCode(65 + index)
}

function setScore(item: ContestProblemItem, value: string | number): void {
  if (!canEdit.value) return
  item.score = Math.max(0, Number(value) || 0)
}

/** 保存编排：problems 全量替换；成功后回比赛管理列表 */
async function save(): Promise<void> {
  if (!canSave.value) return
  const body = payload.value
  saving.value = true
  try {
    await (teamId.value
      ? updateTeamContest(teamId.value, contestId.value, body)
      : updateContest(contestId.value, body))
    baseline.value = JSON.stringify(body)
    message.success(t('common.success'))
    if (props.embedded) emit('saved')
    else void router.push(listPath.value)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    saving.value = false
  }
}

function goPrev(): void {
  if (saving.value) return
  void router.push(basicPath.value)
}
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col"
    :class="embedded ? 'lg:min-h-[340px] lg:flex-1' : 'min-h-full px-4 pb-12 pt-4 sm:px-6'">
    <header class="flex shrink-0 flex-wrap items-center gap-2">
      <template v-if="!embedded">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ t('contests.wizard.arrange') }}
        </h1>
        <span class="text-[12px] font-medium text-muted-foreground">2 / 2</span>
      </template>
      <span v-else class="mr-auto text-sm font-medium">
        {{ t('contests.list.problems') }}
        <span v-if="!loading" class="ml-2 text-xs text-muted-foreground">{{ t('contests.list.problemCount', { count: draftProblems.length }) }}</span>
      </span>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button v-if="!embedded" type="button" variant="outline" :disabled="saving" @click="goPrev">
          {{ t('contests.wizard.prev') }}
        </Button>
        <Skeleton v-if="loading" class="h-9 w-14" />
        <Button v-else-if="canManage" type="button" :disabled="!canSave" :aria-busy="saving" @click="save">
          <PageActionLabel :loading="saving">{{ t('action.save') }}</PageActionLabel>
        </Button>
      </div>
    </header>
    <div class="flex min-h-0 flex-1 flex-col gap-3" :class="embedded ? 'mt-3' : 'mt-5'">
      <div v-if="!embedded" class="text-sm font-medium">
        {{ contestTitle }}
        <span v-if="!loading" class="ml-2 text-xs text-muted-foreground">{{ t('contests.list.problemCount', { count: draftProblems.length }) }}</span>
      </div>
      <div class="grid min-h-0 flex-1 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section class="flex min-h-0 min-w-0 flex-col">
          <LineList
            :items="draftProblems"
            :loading="loading"
            :aria-busy="loading"
            :empty-text="t('contests.list.problemsEmpty')"
            :get-key="(item: ContestProblemItem) => item.problem_id"
            class="min-h-0 rounded-lg border"
          >
            <template #item="{ item, index }">
              <div
                class="flex items-center gap-2 px-2 py-2 transition-colors hover:bg-muted/50"
                :class="{ 'opacity-40': dragIndex === index, 'ring-1 ring-inset ring-primary': overIndex === index }"
                :draggable="canEdit"
                @dragstart="onDragStart(index, $event)"
                @dragover="onDragOver(index, $event)"
                @drop.prevent="onDrop(index)"
                @dragend="resetDrag"
              >
                <GripVertical class="size-4 shrink-0 cursor-grab text-muted-foreground" />
                <span
                  class="grid size-6 shrink-0 place-items-center rounded bg-muted text-[12px] font-semibold text-muted-foreground"
                >
                  {{ letter(index) }}
                </span>
                <Input
                  v-if="isIOI"
                  :model-value="item.score"
                  :disabled="!canEdit"
                  type="number"
                  min="0"
                  class="h-8 w-[76px] text-sm"
                  :aria-label="t('contests.list.problemScore')"
                  @update:model-value="(value) => setScore(item, value)"
                />
                <RouterLink
                  :to="previewTarget(item.problem_id)"
                  target="_blank"
                  rel="noopener"
                  draggable="false"
                  class="min-w-0 flex-1 text-sm font-medium hover:text-primary"
                >
                  <OverflowText :text="item.title" :focusable="false" />
                </RouterLink>
                <span
                  v-if="item.difficulty != null"
                  class="shrink-0 text-[12px] tabular-nums text-muted-foreground"
                >
                  {{ item.difficulty }}
                </span>
                <div class="flex shrink-0 items-center gap-0.5">
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    :disabled="!canEdit || index === 0"
                    :aria-label="t('action.moveUp')"
                    @click="moveDraft(index, -1)"
                  >
                    <ArrowUp class="size-3.5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    :disabled="!canEdit || index === draftProblems.length - 1"
                    :aria-label="t('action.moveDown')"
                    @click="moveDraft(index, 1)"
                  >
                    <ArrowDown class="size-3.5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    class="text-muted-foreground hover:text-destructive"
                    :disabled="!canEdit"
                    :aria-label="t('contests.list.removeProblem')"
                    @click="removeDraft(item)"
                  >
                    <Trash class="size-3.5" />
                  </Button>
                </div>
              </div>
            </template>
          </LineList>
        </section>

        <section class="flex min-h-0 min-w-0 flex-col gap-3">
          <h3 class="text-sm font-medium">{{ t('contests.list.pickProblem') }}</h3>

          <div class="flex flex-wrap items-center gap-2">
            <div class="relative min-w-[140px] flex-1">
              <Search
                class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                :model-value="poolKeyword"
                :disabled="!canEdit"
                class="h-10 pl-9 text-sm"
                :placeholder="t('contests.list.pickProblem')"
                @update:model-value="(value) => (poolKeyword = String(value))"
                @keyup.enter="searchPool(poolKeyword)"
              />
            </div>

            <div v-if="hasTeamOrganization" class="ml-auto flex shrink-0 items-center gap-2">
              <Checkbox :id="orgFilterId" :model-value="orgOnly" :disabled="!canEdit" @update:model-value="toggleOrganization" />
              <label :for="orgFilterId" class="cursor-pointer text-[13px] text-muted-foreground">{{ t('problemSets.picker.orgOnly') }}</label>
            </div>
          </div>

          <LineList
            class="min-h-0"
            :items="poolOptions"
            :loading="loading || poolLoading"
            :aria-busy="loading || poolLoading"
            :empty-text="t('contests.detail.noResult')"
            :get-key="(item: PoolCandidate) => item.problem_id"
            :total="poolTotal"
            :page="poolPage"
            :page-size="poolPageSize"
            :page-sizes="[10, 20, 50, 100]"
            :show-pager="canManage && stageEditable && !loading && (poolTotal > 0 || !poolLoading)"
            show-size-picker
            fit-pager-to-container
            @update:page="changePoolPage"
            @update:page-size="changePoolPageSize"
          >
            <template #item="{ item }">
              <button
                type="button"
                class="flex w-full items-center gap-2 px-1 py-2 text-left transition-colors hover:bg-muted/60"
                :disabled="!canEdit"
                @click="addFromPool(item)"
              >
                <OverflowText :text="item.title" class="min-w-0 flex-1 text-sm" />
                <span
                  v-if="item.difficulty != null"
                  class="shrink-0 text-[12px] tabular-nums text-muted-foreground"
                >
                  {{ item.difficulty }}
                </span>
                <Plus class="size-4 shrink-0 text-muted-foreground" />
              </button>
            </template>
          </LineList>
        </section>
      </div>
    </div>
  </div>
</template>
