<script setup lang="ts">
/**
 * 团队比赛创建页（/teams/:teamId/contests/new）：团队空间直接创建
 * （contest_type='team'）；创建成功进入比赛编辑页编排题目。
 * 字段区与后台创建共用 ContestBasicFields，仅在页面壳、权限与提交动作上不同。
 */
import { reactive, ref, useId } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2, RefreshCw } from '@lucide/vue'

import { createTeamContest } from '@/api/teams'
import ErrorState from '@/components/common/ErrorState.vue'
import ContestBasicFields from '@/components/contests/ContestBasicFields.vue'
import {
  createContestBasicForm,
  validateContestTimes,
} from '@/components/contests/contest-form'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import { message } from '@/utils/feedback'
import { trimMarkdownSource } from '@/utils/markdownSource'
import { useTeamAdminGate } from './useTeamAdminGate'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const formId = useId()

const teamId = String(route.params.teamId)
const {
  team,
  allowed,
  loading: gateLoading,
  failed,
  forbidden,
  load: reloadGate,
} = useTeamAdminGate(teamId)

const submitting = ref(false)
const form = reactive(createContestBasicForm())

function backToTeam(): void {
  void router.replace(`/teams/${teamId}`)
}

async function submit(): Promise<void> {
  if (submitting.value || gateLoading.value || !allowed.value || failed.value || team.value?.status !== 'active') return
  if (!form.title.trim()) {
    message.warning(t('teams.space.contestTitleRequired'))
    return
  }
  const timeError = validateContestTimes(form)
  if (timeError) {
    message.error(t(timeError))
    return
  }
  submitting.value = true
  try {
    const contest = await createTeamContest(teamId, {
      title: form.title.trim(),
      identifier_prompt: form.identifierPrompt,
      description: trimMarkdownSource(form.description) || undefined,
      rule_type: form.rule_type,
      visibility: form.visibility,
      start_time: new Date(form.start!).toISOString(),
      end_time: new Date(form.end!).toISOString(),
      register_start_time: new Date(form.regStart!).toISOString(),
      register_end_time: new Date(form.regEnd!).toISOString(),
      problems: [],
    })
    message.success(t('teams.space.contestCreated'))
    await router.replace(`/teams/${teamId}/contests/${contest.id}/edit/problems`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col px-4 pb-12 pt-4 sm:px-6">
    <header class="flex flex-wrap items-end justify-between gap-3">
      <div class="min-w-0">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ t('teams.space.createContest') }}
        </h1>
        <p class="mt-2 text-sm leading-5 text-muted-foreground">
          {{ t('teams.space.contestArrangeHint') }}
        </p>
      </div>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button type="button" variant="outline" :disabled="submitting" @click="backToTeam">
          {{ t('action.cancel') }}
        </Button>
        <Skeleton v-if="gateLoading" aria-hidden="true" class="h-9 w-28" />
        <Button v-else-if="allowed && !failed" type="submit" :form="formId" :disabled="submitting || team?.status !== 'active'" :aria-busy="submitting">
          <PageActionLabel :loading="submitting">{{ t('contests.wizard.next') }}</PageActionLabel>
        </Button>
      </div>
    </header>

    <div class="my-5 h-px bg-border" role="separator" />

    <div v-if="gateLoading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="!allowed || failed" class="list-empty">
      <ErrorState :message="forbidden ? t('teams.detail.forbidden') : t('teams.detail.loadFailed')">
        <template #actions>
          <Button v-if="failed" variant="outline" size="sm" @click="reloadGate">
            <RefreshCw class="size-3.5" />
            {{ t('action.refresh') }}
          </Button>
        </template>
      </ErrorState>
    </div>

    <form v-else :id="formId" class="space-y-8" @submit.prevent="submit">
      <ContestBasicFields
        :form="form"
        id-prefix="team-contest"
        :show-logo="false"
        :show-freeze="false"
        :title-hint="t('teams.space.contestTitleHint')"
        :rule-hint="t('teams.space.contestRuleHint')"
        :time-hint="t('teams.space.contestTimeHint')"
      />

      <p v-if="form.visibility === 'unlisted'" class="text-sm text-muted-foreground">
        {{ t('contests.invite.saveFirst') }}
      </p>
    </form>
  </div>
</template>