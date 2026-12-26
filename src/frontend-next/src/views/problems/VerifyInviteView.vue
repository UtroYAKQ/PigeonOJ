<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, LogIn } from '@lucide/vue'

import { runProblemCode, listMyVerificationSubmissions } from '@/api/judge'
import { resolveVerifyInvite, submitVerifyCode } from '@/api/problems'
import InlineNotice from '@/components/common/InlineNotice.vue'
import BrandMark from '@/layout/BrandMark.vue'
import MySubmissionsDialog from '@/components/problem/MySubmissionsDialog.vue'
import ProblemWorkbench from '@/components/problem/ProblemWorkbench.vue'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import { useCodeDraft } from '@/composables/useCodeDraft'
import { useSelfTest } from '@/composables/useSelfTest'
import { readPreferredLanguage } from '@/composables/usePreferredLanguage'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import type { ProblemLanguage, SubmissionListQuery } from '@/types'

type InviteResolution = Awaited<ReturnType<typeof resolveVerifyInvite>>

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()
const appStore = useAppStore()

const resolving = ref(true)
const failed = ref('')
const invite = ref<InviteResolution | null>(null)
const language = ref<ProblemLanguage>(readPreferredLanguage())
const code = ref('')
const submitting = ref(false)
const confirming = ref(false)
// 验题代码本地草稿 + 语言偏好：按「用户+题目+语言」持久化，切换 / 刷新不丢
const { restore: restoreDraft } = useCodeDraft({
  problemId: () => invite.value?.problem_id ?? '',
  cloud: () => invite.value ? { context: 'verify-invite', inviteToken: token.value } : null,
  code,
  language,
})

const token = computed(() => String(route.params.token ?? ''))
const loginRedirect = computed(() => `/verify/${token.value}`)
const problem = computed(() =>
  invite.value ? { ...invite.value, id: invite.value.problem_id, title: invite.value.problem_title } : null,
)
const submissionsOpen = ref(false)

async function loadMySubmissions(query: SubmissionListQuery) {
  const resolved = invite.value
  if (!resolved) throw new Error(t('problems.detail.loadFailed'))
  return listMyVerificationSubmissions(resolved.problem_id, query, token.value)
}

const { selfTestInput, selfTesting, selfTestResult, runSelfTest } = useSelfTest(
  () => invite.value?.problem_id ?? '',
  { runner: (payload) => runProblemCode({ ...payload, invite_token: token.value }) },
)

function selfTest(): void {
  if (userStore.isLoggedIn && invite.value && !submitting.value && !confirming.value) {
    void runSelfTest({ code: code.value, language: language.value })
  }
}

async function resolve(): Promise<void> {
  resolving.value = true
  failed.value = ''
  try {
    invite.value = await resolveVerifyInvite(token.value)
    restoreDraft(invite.value.allowed_languages)
  } catch (error) {
    failed.value = error instanceof Error ? error.message : t('problems.verify.invalid')
  } finally {
    resolving.value = false
  }
}

onMounted(resolve)

async function submit(): Promise<void> {
  if (!userStore.isLoggedIn || !invite.value || !code.value.trim() || submitting.value || confirming.value || selfTesting.value) return
  confirming.value = true
  try {
    const ok = await confirmDialog({
      title: t('problems.verify.submit'),
      content: t('problems.verify.submitConfirm'),
      positiveText: t('problems.verify.submit'),
      negativeText: t('action.cancel'),
    })
    if (!ok) return
    submitting.value = true
    const result = await submitVerifyCode(invite.value.problem_id, {
      language: language.value,
      code: code.value,
      invite_token: token.value,
    })
    message.success(t('problems.verify.submitted'))
    router.push(`${loginRedirect.value}/submissions/${result.submission_id}`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    submitting.value = false
    confirming.value = false
  }
}
</script>

<template>
  <div class="mx-auto min-h-dvh w-full max-w-[1200px] 2xl:max-w-[1680px] bg-background px-4 pb-8 pt-4 text-foreground sm:px-6">
    <header class="mb-4">
      <router-link to="/" class="flex w-fit items-center gap-2.5 text-[14px] font-semibold">
        <BrandMark size="sm" />
        <span>{{ appStore.siteName }}</span>
      </router-link>
    </header>

    <div v-if="resolving" class="grid h-[60vh] place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="failed" class="grid place-items-center py-16">
      <Card class="w-full max-w-[520px] px-6 py-10 text-center">
        <p class="text-[15px] font-semibold">{{ t('problems.verify.invalid') }}</p>
        <p class="mt-1.5 text-[13px] text-muted-foreground">{{ failed }}</p>
        <Button variant="outline" size="sm" class="mt-5" @click="router.push('/')">
          {{ t('problems.verify.backHome') }}
        </Button>
      </Card>
    </div>

    <template v-else-if="invite && problem">
      <ProblemWorkbench
        v-model:code="code"
        v-model:language="language"
        v-model:self-test-input="selfTestInput"
        stacked
        bookmark-disabled
        :problem="problem"
        :show-solution="false"
        :submitting="submitting"
        :submit-disabled="!code.trim() || !userStore.isLoggedIn || confirming || selfTesting"
        :self-testing="selfTesting"
        :self-test-result="selfTestResult"
        @show-submissions="submissionsOpen = true"
        @submit="submit"
        @self-test="selfTest"
      >
        <template #problem-details>
          <span v-if="invite.expires_at" class="tabular-nums">
            {{ t('problems.verify.expiresLabel') }}：{{ formatDateTime(invite.expires_at) }}
          </span>
          <span v-else>{{ t('problems.verify.noExpiry') }}</span>
        </template>
        <template v-if="!userStore.isLoggedIn" #editor-unavailable>
          <div class="flex flex-col gap-2">
            <InlineNotice tone="warning">
              {{ t('problems.verify.loginRequired') }}
            </InlineNotice>
            <Button
              class="w-fit"
              @click="router.push({ path: '/login', query: { redirect: loginRedirect } })"
            >
              <LogIn class="size-4" />
              {{ t('problems.verify.goLogin') }}
            </Button>
          </div>
        </template>
      </ProblemWorkbench>
      <MySubmissionsDialog
        v-model:open="submissionsOpen"
        :problem-id="problem.id"
        :submissions-base="loginRedirect"
        :load-page="loadMySubmissions"
      />
    </template>
  </div>
</template>
