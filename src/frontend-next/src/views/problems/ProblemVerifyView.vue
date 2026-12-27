<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { KeyRound, Loader2 } from '@lucide/vue'

import { getOrgProblem } from '@/api/orgs'
import { listMyVerificationSubmissions } from '@/api/judge'
import {
  applyTestCases,
  getProblem,
  initVerification,
  publishProblem,
  submitVerifyCode,
} from '@/api/problems'

import { getTeamProblem } from '@/api/teams'
import ToneBadge from '@/components/common/ToneBadge.vue'
import MySubmissionsDialog from '@/components/problem/MySubmissionsDialog.vue'
import ProblemWorkbench from '@/components/problem/ProblemWorkbench.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { TooltipHint } from '@/components/ui/tooltip'
import { useCodeDraft } from '@/composables/useCodeDraft'
import { useSelfTest } from '@/composables/useSelfTest'
import { readPreferredLanguage } from '@/composables/usePreferredLanguage'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { ProblemDetail, ProblemLanguage } from '@/types'
import VerifyInviteDialog from '@/views/problems/components/VerifyInviteDialog.vue'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()

const loading = ref(true)
const problemId = String(route.params.id ?? route.params.problemId)
/** 团队 / 组织上下文：跳转与评测结果均留在本上下文路由 */
const teamId = route.params.teamId ? String(route.params.teamId) : null
const isTeam = teamId !== null
const orgId = route.params.orgId ? String(route.params.orgId) : null
const isOrg = orgId !== null
/** 完整详情（含验题状态），驱动门禁与状态标签 */
const detail = ref<ProblemDetail | null>(null)
useNavigationCrumbTitle(() => detail.value?.title)

// ---- 工作台状态（v-model 双向绑定给 ProblemWorkbench）----
const code = ref('')
const language = ref<ProblemLanguage>(readPreferredLanguage())
// 验题代码本地草稿 + 语言偏好：按「用户+题目+语言」持久化，切换 / 刷新 / 提交后不丢
const { restore: restoreDraft } = useCodeDraft({
  problemId: () => problemId,
  cloud: () => ({ context: 'verify' }),
  code,
  language,
})

// ---- 用户自测（控制台面板；验题人调试代码用，与做题页同款）----
const {
  selfTestInput,
  selfTesting,
  selfTestResult,
  runSelfTest: doSelfTest,
} = useSelfTest(() => problemId)

// ---- 验题状态标签与发布门禁（以后端 needs_reverification 为准）----
type VerifyState = 'verified' | 'pending' | 'stale' | 'unverified'

const state = computed<VerifyState>(() => {
  if (!detail.value?.is_verified) return 'unverified'
  // 已验待生效：needs_reverification 此时为真，但不需要重验，只差显式生效
  if (detail.value.case_status === 'verified') return 'pending'
  return detail.value.needs_reverification ? 'stale' : 'verified'
})

/** 卡片头只放短标签（与「我的题目」列表口径一致）；通过时间 / 变更原因收进悬停提示 */
const stateLabel = computed(() => {
  if (state.value === 'verified') return t('problems.manage.verifiedTag')
  if (state.value === 'pending') return t('problems.manage.pendingApplyTag')
  return state.value === 'stale'
    ? t('problems.manage.reverifyTag')
    : t('problems.manage.unverifiedTag')
})
const stateHint = computed(() => {
  if (state.value === 'verified') {
    return detail.value?.verified_at
      ? t('problems.manage.verifiedAt', { time: formatDateTime(detail.value.verified_at) })
      : ''
  }
  if (state.value === 'pending') return t('problems.manage.pendingApplyHint')
  return state.value === 'stale' ? t('problems.manage.reverifyRequired') : ''
})

const publishBlocked = computed(
  () => !detail.value?.is_verified || Boolean(detail.value?.needs_reverification) || detail.value.status === 'published',
)
const publishHint = computed(() =>
  state.value === 'pending'
    ? t('problems.manage.publishNeedApply')
    : t('problems.manage.publishNeedVerified'),
)

/** 上下文内题目基路径（我的提交弹窗按 基路径/submissions/:id 跳转） */
const problemBase = computed(() =>
  isOrg
    ? `/orgs/${orgId}/problems/${problemId}`
    : isTeam
      ? `/teams/${teamId}/problems/${problemId}`
      : `/problems/${problemId}`,
)
const submissionsBase = computed(() => `${problemBase.value}/submissions`)

// ---- 自行验题提交（工作台主按钮触发）----
const submitting = ref(false)

/** 确保存在进行中的验题记录（已有 pending 时忽略 3003 直接尝试提交） */
async function ensureSelfVerification(): Promise<void> {
  try {
    await initVerification(problemId, {})
  } catch {
    /* 已有进行中的验题（3003）等场景：交由提交接口给出最终错误 */
  }
}

async function onSubmit(): Promise<void> {
  if (!detail.value?.can_manage || !code.value.trim() || busy.value) return
  submitting.value = true
  try {
    await ensureSelfVerification()
    const result = await submitVerifyCode(problemId, {
      code: code.value,
      language: language.value,
    })
    message.success(t('problems.verify.submitted'))
    void router.push(`${submissionsBase.value}/${result.submission_id}`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
  }
}

function runSelfTest(): void {
  if (!detail.value?.can_manage || busy.value) return
  void doSelfTest({ language: language.value, code: code.value })
}

// ---- 我的提交弹窗（工作台「我的提交」按钮触发时才请求 + 分页）----
const subsOpen = ref(false)

// ---- 邀请验题 / 发布 / 生效 ----
const inviteOpen = ref(false)
const publishing = ref(false)
const applying = ref(false)
const confirming = ref(false)
const actionBusy = computed(() => submitting.value || publishing.value || applying.value || confirming.value || inviteOpen.value || selfTesting.value)
const busy = computed(() => loading.value || actionBusy.value)

async function onPublish(): Promise<void> {
  if (!detail.value?.can_manage || publishBlocked.value || busy.value) return
  confirming.value = true
  try {
    const ok = await confirmDialog({
      title: t('problems.detail.publish'),
      content: t('problems.manage.publishConfirm'),
      positiveText: t('problems.detail.publish'),
      negativeText: t('action.cancel'),
    })
    if (!ok) return
    publishing.value = true

    await publishProblem(problemId)
    message.success(t('problems.detail.publishSuccess'))
    // 发布成功后回到管理工作台（前台详情页不承载管理动线）
    void router.push(isOrg ? `/orgs/${orgId}` : '/admin/problems')
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    publishing.value = false
    confirming.value = false
  }
}

/** 显式生效：把已通过验题的暂存集晋升为生效集（验题与晋升解耦） */
async function onApply(): Promise<void> {
  if (!detail.value?.can_manage || detail.value.case_status !== 'verified' || busy.value) return
  applying.value = true
  try {
    await applyTestCases(problemId)
    message.success(t('problems.manage.applySuccess'))
    await loadExisting()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    applying.value = false
  }
}

async function loadExisting(): Promise<void> {
  loading.value = true
  try {
    const loaded: ProblemDetail = await (isOrg
      ? getOrgProblem(orgId!, problemId)
      : isTeam
        ? getTeamProblem(teamId!, problemId)
        : getProblem(problemId))
    if (!loaded.can_manage) {
      detail.value = null
      throw new Error(t('problems.create.noPermission'))
    }
    loaded.allowed_languages = loaded.pending_languages ?? loaded.allowed_languages
    if (!detail.value) restoreDraft(loaded.allowed_languages)
    detail.value = loaded
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('problems.detail.loadFailed'))
    void router.push(isOrg ? `/orgs/${orgId}` : isTeam ? `/teams/${teamId}` : '/admin/problems')
  } finally {
    loading.value = false
  }
}

function goPrev(): void {
  if (!detail.value?.can_manage || busy.value) return
  void router.push(
    isOrg
      ? `/orgs/${orgId}/problems/${problemId}/edit/cases`
      : isTeam
        ? `/teams/${teamId}/problems/${problemId}/edit/cases`
        : `/admin/problems/${problemId}/edit/cases`,
  )
}

function cancelEdit(): void {
  if (actionBusy.value) return
  // 未发布离开：草稿保留，可随时从管理工作台继续
  void router.push(isOrg ? `/orgs/${orgId}` : isTeam ? `/teams/${teamId}` : '/admin/problems')
}

onMounted(() => {
  void loadExisting()
})
</script>

<template>
  <div
    class="mx-auto min-h-full w-full max-w-[1200px] 2xl:max-w-[1680px] px-4 pb-8 pt-4 sm:px-6"
  >
    <!-- 三步向导统一：不展示步骤条，导航 / 操作按钮收进标题栏 -->
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3">
      <div class="flex min-w-0 flex-wrap items-center gap-2">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ t('problems.wizard.verifyPublish') }}
        </h1>
        <!-- 验题状态短标签：详情（通过时间 / 变更原因）收进悬停提示 -->
        <TooltipHint v-if="detail" :text="stateHint">
          <ToneBadge
            v-if="state !== 'unverified'"
            :tone="state === 'verified' ? 'success' : state === 'pending' ? 'info' : 'warning'"
            :label="stateLabel"
          />
          <ToneBadge v-else tone="default" :label="stateLabel" />
        </TooltipHint>
      </div>

      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button variant="outline" :disabled="actionBusy" @click="cancelEdit">{{ t('action.cancel') }}</Button>
        <div v-if="loading && !detail" aria-hidden="true" class="h-9 w-64 animate-pulse rounded-md bg-muted" />
        <template v-else-if="detail?.can_manage">
          <Button variant="outline" :disabled="busy" @click="goPrev">
            {{ t('problems.wizard.prev') }}
          </Button>
          <Button variant="outline" :disabled="busy" @click="inviteOpen = true">
            <KeyRound class="size-4" />
            {{ t('problems.manage.inviteVerify') }}
          </Button>
          <Button
            variant="outline"
            :disabled="busy || detail.case_status !== 'verified'"
            :aria-busy="applying"
            @click="onApply"
          >
            <PageActionLabel :loading="applying">{{ t('problems.manage.applyStaged') }}</PageActionLabel>
          </Button>
          <TooltipHint :text="publishHint" :disabled="!publishBlocked || detail.status === 'published'">
            <span class="inline-flex">
              <Button :disabled="publishBlocked || busy" :aria-busy="publishing" @click="onPublish">
                <PageActionLabel :loading="publishing">{{ t('problems.detail.publish') }}</PageActionLabel>
              </Button>
            </span>
          </TooltipHint>
        </template>
      </div>
    </header>

    <div class="my-5 h-px shrink-0 bg-border" role="separator" />

    <div v-if="loading && !detail" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <!-- 题面自然展开，编辑器沿页面排在下方。 -->
    <ProblemWorkbench
      v-else-if="detail"
      stacked
      show-visibility
      show-authoring-status
      v-model:code="code"
      v-model:language="language"
      v-model:self-test-input="selfTestInput"
      :problem="detail"
      :submitting="submitting"
      :submit-disabled="!code.trim() || busy"
      :self-testing="selfTesting"
      :self-test-result="selfTestResult"
      :show-solution="false"
      @show-submissions="subsOpen = true"
      @submit="onSubmit"
      @self-test="runSelfTest"
    />

    <div v-else class="list-empty text-[13px] text-muted-foreground">
      {{ t('problems.detail.loadFailed') }}
    </div>

    <MySubmissionsDialog
      v-model:open="subsOpen"
      :problem-id="problemId"
      :submissions-base="problemBase"
      :load-page="(query) => listMyVerificationSubmissions(problemId, query)"
    />

    <VerifyInviteDialog v-model:open="inviteOpen" :problem-id="problemId" />
  </div>
</template>
