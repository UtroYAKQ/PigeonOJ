<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { virtualApi } from '@/api/virtual'
import { homeworkApi } from '@/api/homework'
import { createSubmission, listMyContestProblemSubmissions, runProblemCode, runPersonal, submitPersonal } from '@/api/judge'
import { getOrgProblem } from '@/api/orgs'
import { getUserEnteredProblem } from '@/api/users'
import { getProblem } from '@/api/problems'
import { createProblemSetSubmission, getProblemSet, getProblemSetProblem } from '@/api/problemSets'
import { createContestSubmission, getContest, getContestProblem, runContestProblemCode } from '@/api/contests'
import {
  createTeamContestSubmission,
  createTeamProblemSubmission,
  createTeamSetProblemSubmission,
  getTeamContest,
  getTeamContestProblem,
  getTeamProblem,
  getTeamSetProblem,
  getTeamProblemSet,
  runTeamContestProblemCode,
  runTeamProblemCode,
  runTeamSetProblemCode,
} from '@/api/teams'
import ContestNoticeDialog from '@/components/problem/ContestNoticeDialog.vue'
import MySubmissionsDialog from '@/components/problem/MySubmissionsDialog.vue'
import ProblemWorkbench from '@/components/problem/ProblemWorkbench.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { useCodeDraft } from '@/composables/useCodeDraft'
import { useUserStore } from '@/stores/user'
import { useContestNotice } from '@/composables/useContestNotice'
import { useSelfTest } from '@/composables/useSelfTest'
import { confirmDialog, message } from '@/utils/feedback'
import type { ContestDetail, ProblemDetail, ProblemLanguage } from '@/types'

const props = defineProps<{ attempt?: { cid: string; sid: string; pid: string } }>()
const emit = defineEmits<{ records: [id?: string] }>()
const attempt = props.attempt
const virtual = attempt && virtualApi(attempt.cid, attempt.sid)
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const { t } = useI18n()

const problem = ref<ProblemDetail | null>(null)
const contestCrumbTitle = ref<string | null>(null)
const homeworkCrumbTitle = ref<string | null>(null)
const setCrumbTitle = ref<string | null>(null)
const contestProblemLetter = ref<string | null>(null)
useNavigationCrumbTitle(() => {
  const title = problem.value?.title
  const letter = contestProblemLetter.value
  return title && letter && !title.startsWith(letter + '. ') ? letter + '. ' + title : title
})
useNavigationCrumbTitle(() => contestCrumbTitle.value, 'breadcrumb.contest')
useNavigationCrumbTitle(() => homeworkCrumbTitle.value, 'breadcrumb.homework')
useNavigationCrumbTitle(() => setCrumbTitle.value, 'breadcrumb.problemSet')
const problemLoading = ref(true)
const submitting = ref(false)
const subsVisible = ref(false)
const language = ref<ProblemLanguage>('cpp17')

const problemId = computed(() => attempt?.pid ?? String(route.params.problemId ?? route.params.id))
const personal = computed(() => route.path.startsWith('/user/problems/') || route.path.startsWith('/user/wrong-book/'))
const orgId = computed(() => (route.params.orgId ? String(route.params.orgId) : null))
const homework = route.params.homeworkId
  ? homeworkApi(String(route.params.teamId), String(route.params.homeworkId))
  : null
const homeworkOpen = ref(false)
const contestTest = ref(false)
const contestReady = ref(false)
// 仅确认框区分提交场景；公共工作台的主按钮始终显示「提交代码」。
const confirmationLabel = computed(() => {
  if (virtual) return t('problems.detail.submit')
  if (contestTest.value) return t('teams.hw.test')
  if (homework) return t('teams.hw.submit')
  return t('problems.detail.submit')
})
const context = computed<
  | 'problems'
  | 'problem-sets'
  | 'contests'
  | 'teams'
  | 'team-sets'
  | 'team-contests'
  | 'orgs'
  | 'wrong-book'
>(() =>
  route.path.startsWith('/user/wrong-book')
    ? 'wrong-book'
    : orgId.value
      ? 'orgs'
      : route.params.teamId && route.params.cid
        ? 'team-contests'
        : route.params.cid
          ? 'contests'
          : route.params.setId && route.params.teamId
            ? 'team-sets'
            : route.params.setId
              ? 'problem-sets'
              : route.params.teamId
                ? 'teams'
                : 'problems',
)
const contextId = computed(() =>
  context.value === 'contests' || context.value === 'team-contests'
    ? String(route.params.cid)
    : context.value === 'team-sets' || context.value === 'problem-sets'
      ? String(route.params.setId)
      : context.value === 'teams'
        ? String(route.params.teamId)
        : '',
)
const teamContextId = computed(() =>
  context.value === 'team-sets' || context.value === 'teams' ? String(route.params.teamId) : '',
)
// 当前写题页即评测与题解子树的根，沿用已编码路径，避免重新拼装各业务前缀。
const submissionsBase = computed(() => route.path.replace(/\/$/, ''))

const contestEnded = ref(false)
let contestPhase: ContestDetail['status'] | undefined
let disposed = false
onBeforeUnmount(() => { disposed = true })

const isContestContext = computed(
  () => context.value === 'contests' || context.value === 'team-contests',
)

/**
 * 比赛详情并发去重：开赛窗口判断与公告检查在挂载时同时发起，
 * 共享同一个 in-flight 请求；请求结束即清除，后续公告轮询仍取最新内容。
 */
let contestInflight: { key: string; promise: Promise<ContestDetail> } | null = null
let contestProblemRefreshRequired = false
let contestProblemRefresh: { key: string; phase: ContestDetail['status'] } | null = null

function refreshContestProblem(): void {
  if (disposed || !contestProblemRefreshRequired || !problem.value || problemLoading.value || !contestPhase) return
  const entry = { key: submissionsBase.value, phase: contestPhase }
  if (contestProblemRefresh?.key === entry.key && contestProblemRefresh.phase === entry.phase) return
  contestProblemRefresh = entry
  // 只替换题面元数据，不重新初始化代码、语言或自测输入。失败后留待下一次轮询重试。
  void getCurrentContestProblem().then((item) => {
    if (disposed || contestProblemRefresh !== entry || entry.key !== submissionsBase.value ||
        entry.phase !== contestPhase || item.id !== problemId.value) return
    problem.value = item
    contestProblemRefreshRequired = false
  }).catch(() => {
    /* 保留旧题面与待刷新标记；实际操作仍由服务器鉴权。 */
  }).finally(() => {
    if (contestProblemRefresh === entry) contestProblemRefresh = null
  })
}

function reconcileInitialContestProblem(): void {
  // 初次详情与题面并行加载，恰好跨越比赛结束时可能获得不同阶段的响应。
  // 这里只触发一次重新取数，不推断或授予题解权限。
  if (contestPhase && problem.value?.can_view_editorial !== undefined &&
      problem.value.can_view_editorial !== (contestPhase === 'finished')) {
    contestProblemRefreshRequired = true
  }
  refreshContestProblem()
}

function fetchContestDetail(): Promise<ContestDetail> {
  const key = submissionsBase.value
  if (contestInflight?.key === key) return contestInflight.promise
  const entry = {
    key,
    promise: null as unknown as Promise<ContestDetail>,
  }
  const request =
    context.value === 'team-contests'
      ? getTeamContest(String(route.params.teamId), contextId.value)
      : getContest(contextId.value)
  entry.promise = request.then((contest) => {
    if (disposed || key !== submissionsBase.value) return contest
    contestCrumbTitle.value = contest.title
    contestProblemLetter.value = contest.problems?.find((item) => item.problem_id === problemId.value)?.letter ?? null
    const firstSnapshot = contestPhase === undefined
    const changed = !firstSnapshot && contestPhase !== contest.status
    contestPhase = contest.status
    contestReady.value = contest.can_submit
    contestTest.value = !!contest.can_test
    contestEnded.value = contest.status === 'finished'
    if (changed) contestProblemRefreshRequired = true
    if (firstSnapshot) reconcileInitialContestProblem()
    else refreshContestProblem()
    return contest
  }).finally(() => {
    if (contestInflight === entry) contestInflight = null
  })
  contestInflight = entry
  return entry.promise
}

function getCurrentContestProblem() {
  return context.value === 'team-contests'
    ? getTeamContestProblem(String(route.params.teamId), contextId.value, problemId.value)
    : getContestProblem(contextId.value, problemId.value)
}

const {
  open: noticeOpen,
  content: noticeContent,
  updatedAt: noticeUpdatedAt,
  start: startContestNotice,
} = useContestNotice({
  enabled: () => isContestContext.value,
  contestId: () => contextId.value,
  accountId: () => userStore.user?.id ?? (userStore.isLoggedIn ? undefined : 'guest'),
  fetchDetail: fetchContestDetail,
})

const solutionsHref = computed(() => {
  if (problem.value?.can_view_editorial === false) return undefined

  if (context.value === 'contests' || context.value === 'team-contests') {
    return contestEnded.value ? `${submissionsBase.value}/solutions` : undefined
  }
  return `${submissionsBase.value}/solutions`
})

const code = ref('')
const { restore: restoreDraft } = useCodeDraft({
  problemId: () => attempt ? attempt.sid + "." + attempt.pid : problemId.value,
  cloud: () => {
    if (attempt || !problem.value) return null
    const team_id = String(route.params.teamId)
    if (homework) return { context: 'homework', team_id, homework_id: String(route.params.homeworkId) }
    if (personal.value) return { context: 'personal' }
    switch (context.value) {
      case 'orgs': return { context: 'orgs', org_id: orgId.value! }
      case 'teams': return { context: 'teams', team_id }
      case 'team-sets': return { context: 'team-sets', team_id, set_id: contextId.value }
      case 'problem-sets': return { context: 'problem-sets', set_id: contextId.value }
      case 'team-contests': return { context: 'team-contests', team_id, contest_id: contextId.value }
      case 'contests': return { context: 'contests', contest_id: contextId.value }
      default: return { context: 'problems' }
    }
  },
  code,
  language,
})

const {
  selfTestInput,
  selfTesting,
  selfTestResult,
  runSelfTest: doSelfTest,
} = useSelfTest(() => problemId.value, {
  runner: personal.value ? runPersonal : homework
    ? (payload) => homework.run(payload.problem_id, {
        language: payload.language, code: payload.code, input: payload.input,
      })
    : context.value === 'team-sets'
      ? (payload) =>
          runTeamSetProblemCode(teamContextId.value, contextId.value, payload.problem_id, {
            language: payload.language,
            code: payload.code,
            input: payload.input,
          })
      : context.value === 'teams'
        ? (payload) =>
            runTeamProblemCode(String(route.params.teamId), payload.problem_id, {
              language: payload.language,
              code: payload.code,
              input: payload.input,
            })
        : ({ problem_id, ...body }) => {
            if (virtual) return virtual.run(problem_id, body)
            if (context.value === 'team-contests')
              return runTeamContestProblemCode(String(route.params.teamId), contextId.value, problem_id, body)
            if (context.value === 'contests')
              return runContestProblemCode(contextId.value, problem_id, body)
            return runProblemCode({ problem_id, ...body })
          },
})

// A new browser tab has no parent-page title registry. Retrieve the name
// through the same authorized set endpoint, without delaying the editor.
async function loadSetCrumbTitle(): Promise<void> {
  const kind = context.value
  if (kind !== 'problem-sets' && kind !== 'team-sets') return
  const path = submissionsBase.value
  const setId = contextId.value
  const teamId = teamContextId.value
  try {
    const detail = await (kind === 'team-sets'
      ? getTeamProblemSet(teamId, setId, { page: 1, page_size: 1 })
      : getProblemSet(setId, { page: 1, page_size: 1 }))
    if (!disposed && path === submissionsBase.value && detail.id === setId) {
      setCrumbTitle.value = detail.title
    }
  } catch {
    // A breadcrumb failure must not break problem solving or expose a name.
  }
}

async function load(): Promise<void> {
  problemLoading.value = true
  try {
    if (virtual) {
      problem.value = await virtual.problem(problemId.value)
      contestReady.value = true
      return
    }
    if (homework) {
      const [item, task] = await Promise.all([homework.problem(problemId.value), homework.detail()])
      homeworkCrumbTitle.value = task.title
      homeworkOpen.value = task.can_submit
      problem.value = item
      return
    }
    problem.value =
      personal.value
        ? await getUserEnteredProblem(problemId.value)
        : context.value === 'orgs'
        ? await getOrgProblem(orgId.value!, problemId.value)
        : isContestContext.value
          ? await getCurrentContestProblem()
          : context.value === 'team-sets'
            ? await getTeamSetProblem(teamContextId.value, contextId.value, problemId.value)
            : context.value === 'problem-sets'
              ? await getProblemSetProblem(contextId.value, problemId.value)
              : context.value === 'teams'
                ? await getTeamProblem(contextId.value, problemId.value)
                : await getProblem(problemId.value)
    if (problem.value && !disposed) void loadSetCrumbTitle()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.loadFailed'))
  } finally {
    restoreDraft(problem.value?.allowed_languages)
    problemLoading.value = false
    if (!virtual && isContestContext.value) reconcileInitialContestProblem()
  }
}

async function loadContestWindow(): Promise<void> {
  if (context.value !== 'contests' && context.value !== 'team-contests') return
  try {
    await fetchContestDetail()
  } catch {
    contestEnded.value = false
  }
}

function openSubs(): void {
  if (virtual) return emit('records')
  subsVisible.value = true
}

async function submit(): Promise<void> {
  if (!problem.value || submitting.value) return
  if (!code.value.trim()) {
    message.warning(t('problems.detail.codeRequired'))
    return
  }
  // 确认框描述的提交模式和上下文须与请求一致，不能在等待确认时随公告轮询切换。
  const target = {
    base: submissionsBase.value,
    problemId: problem.value.id,
    context: context.value,
    contextId: contextId.value,
    teamId: String(route.params.teamId),
    teamContextId: teamContextId.value,
    personal: personal.value,
    testOnly: contestTest.value,
    phase: contestPhase,
    body: { language: language.value, code: code.value },
  }
  const ok = await confirmDialog({
    title: confirmationLabel.value,
    content: target.testOnly ? t('teams.hw.testConfirm') : t('problems.detail.submitConfirm'),
    positiveText: confirmationLabel.value,
    negativeText: t('action.cancel'),
  })
  if (!ok || disposed || submitting.value) return
  if (target.base !== submissionsBase.value || target.problemId !== problem.value?.id ||
      target.problemId !== problemId.value || (!virtual && isContestContext.value &&
        (target.phase !== contestPhase || target.testOnly !== contestTest.value || !contestReady.value))) {
    message.warning(t('problems.detail.submissionContextChanged'))
    return
  }
  submitting.value = true
  try {
    let result: { submission_id: string }
    if (virtual) {
      result = await virtual.submit(target.problemId, target.body)
      emit('records', result.submission_id)
      return
    }
    if (homework) {
      result = await homework.submit(target.problemId, target.body)
    } else if (target.context === 'team-contests') {
      result = await createTeamContestSubmission(
        target.teamId,
        target.contextId,
        target.problemId,
        target.body,
        target.testOnly,
      )
    } else if (target.context === 'contests') {
      result = await createContestSubmission(target.contextId, target.problemId, target.body, target.testOnly)
    } else if (target.context === 'team-sets') {
      result = await createTeamSetProblemSubmission(
        target.teamContextId,
        target.contextId,
        target.problemId,
        target.body,
      )
    } else if (target.context === 'problem-sets') {
      result = await createProblemSetSubmission(target.contextId, target.problemId, target.body)
    } else if (target.personal) {
      result = await submitPersonal(target.problemId, target.body)
    } else if (target.context === 'teams') {
      result = await createTeamProblemSubmission(target.contextId, target.problemId, target.body)
    } else {
      result = await createSubmission({
        problem_id: target.problemId,
        ...target.body,
      })
    }
    if (!disposed && target.base === submissionsBase.value) {
      void router.push(`${target.base}/submissions/${result.submission_id}`)
    }
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.submitFailed'))
  } finally {
    submitting.value = false
  }
}

async function runSelfTest(): Promise<void> {
  if (!problem.value) return
  await doSelfTest({ language: language.value, code: code.value })
}

onMounted(() => {
  // 编辑器 chunk 与题目请求并行下载：CodeEditor 挂载时会命中同一模块缓存，
  // 不再等 API 返回、Workbench 挂载后才开始拉 CodeMirror。
  void import('@/components/common/CodeEditorImpl.vue')
  if (!virtual) void loadContestWindow()
  void load()
  if (!virtual && isContestContext.value) startContestNotice()
})
</script>

<template>
  <div class="min-h-[60vh] p-3 min-[900px]:h-full">
    <!-- 骨架屏保持写题页布局：用户点开后立即看到结构，而不是空白转圈 -->
    <div
      v-if="problemLoading"
      class="grid h-full min-h-[420px] gap-3 min-[900px]:grid-cols-2"
      aria-busy="true"
    >
      <div class="rounded-xl border border-border bg-card p-4">
        <Skeleton class="h-6 w-2/3" />
        <div class="mt-5 space-y-2.5">
          <Skeleton
            v-for="n in 8"
            :key="n"
            class="h-3.5"
            :class="n % 4 === 0 ? 'w-3/5' : 'w-full'"
          />
        </div>
        <Skeleton class="mt-6 h-4 w-24" />
        <div class="mt-3 space-y-2.5">
          <Skeleton
            v-for="n in 4"
            :key="`b-${n}`"
            class="h-3.5"
            :class="n % 3 === 0 ? 'w-1/2' : 'w-full'"
          />
        </div>
      </div>
      <div class="flex min-h-[360px] flex-col gap-2">
        <div class="flex items-center gap-2">
          <Skeleton class="h-8 w-28" />
          <Skeleton class="ml-auto h-8 w-20" />
          <Skeleton class="h-8 w-20" />
        </div>
        <Skeleton class="min-h-[220px] flex-1 rounded-xl" />
        <Skeleton class="h-10 rounded-lg" />
      </div>
    </div>

    <ProblemWorkbench
      v-else-if="problem"
      v-model:code="code"
      v-model:language="language"
      v-model:self-test-input="selfTestInput"
      :problem="problem"
      :submitting="submitting"
      :submit-disabled="!code.trim() || (isContestContext && !contestReady) || (!!homework && !homeworkOpen)"
      :self-testing="selfTesting"
      :self-test-result="selfTestResult"
      :solutions-href="solutionsHref"
      :show-solution="false"
      :bookmark-disabled="!!virtual || (isContestContext && !contestEnded)"
      hide-published-status
      @show-submissions="openSubs"
      @submit="submit"
      @self-test="runSelfTest"
    />

    <div v-else class="grid h-full place-items-center text-[13px] text-muted-foreground">
      {{ t('problems.detail.loadFailed') }}
    </div>

    <MySubmissionsDialog
      v-model:open="subsVisible"
      :problem-id="problemId"
      :submissions-base="submissionsBase"
      :load-page="isContestContext ? (query) => listMyContestProblemSubmissions(contextId, problemId, query) : undefined"
    />

    <ContestNoticeDialog
      v-model:open="noticeOpen"
      :content="noticeContent"
      :updated-at="noticeUpdatedAt"
    />
  </div>
</template>
