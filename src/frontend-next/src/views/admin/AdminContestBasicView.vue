<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, reactive, ref, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Skeleton } from '@/components/ui/skeleton'
import ContestManagementSkeleton from './contest-components/ContestManagementSkeleton.vue'

import { createContest, getContest, updateContest } from '@/api/contests'
import { createTeamContest, getTeamContest, updateTeamContest } from '@/api/teams'
import ContestBasicFields from '@/components/contests/ContestBasicFields.vue'
import {
  createContestBasicForm,
  validateContestTimes,
  type ContestBasicFormState,
} from '@/components/contests/contest-form'
import { Button } from '@/components/ui/button'
import { message } from '@/utils/feedback'
import type { ContestCreatePayload } from '@/types'

const props = defineProps<{ embedded?: boolean; busy?: boolean }>()
const emit = defineEmits<{ saved: []; 'update:saving': [value: boolean] }>()

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const formId = useId()

const editingId = computed(() => (route.params.cid ? String(route.params.cid) : null))
const teamId = computed(() => (route.params.teamId ? String(route.params.teamId) : null))
const listPath = computed(() => (teamId.value ? `/teams/${teamId.value}` : '/admin/contests'))

function arrangePath(id: string): string {
  return teamId.value
    ? `/teams/${teamId.value}/contests/${id}/edit/problems`
    : `/admin/contests/${id}/edit/problems`
}

const loading = ref(Boolean(editingId.value))
const saving = ref(false)
const identifierLocked = ref(false)
const canManage = ref(!editingId.value)
const stageEditable = ref(!editingId.value)
const loadFailed = ref(false)
const editable = computed(() => canManage.value && stageEditable.value && !loading.value && !loadFailed.value)
watch(saving, (value) => emit('update:saving', value), { flush: 'sync' })

const form = reactive(createContestBasicForm())
const baseline = ref('')
const loadedCrumbTitle = ref('')
useNavigationCrumbTitle(() => loadedCrumbTitle.value)
function formPayload(): ContestCreatePayload | null {
  const title = form.title.trim()
  if (!title || validateContestTimes(form, { checkFreeze: true })) return null
  return {
    title,
    identifier_prompt: form.identifierPrompt,
    description: form.description || null,
    logo: form.logo || null,
    rule_type: form.rule_type,
    visibility: form.visibility,
    start_time: new Date(form.start!).toISOString(),
    end_time: new Date(form.end!).toISOString(),
    register_start_time: new Date(form.regStart!).toISOString(),
    register_end_time: new Date(form.regEnd!).toISOString(),
    // 封榜时间：null = 不封榜（清空选择器即取消封榜）
    freeze_time: form.freezeAt == null ? null : new Date(form.freezeAt).toISOString(),
  }
}

const payload = computed(formPayload)
const canSave = computed(() => editable.value && !saving.value && !props.busy && payload.value !== null
  && (!props.embedded || JSON.stringify(payload.value) !== baseline.value))

onMounted(async () => {
  if (!editingId.value) return
  loading.value = true
  try {
    const detail = await (teamId.value
      ? getTeamContest(teamId.value, editingId.value)
      : getContest(editingId.value))
    canManage.value = detail.can_manage
    loadedCrumbTitle.value = detail.title
    stageEditable.value = detail.status === 'scheduled'
    identifierLocked.value = detail.registered_count > 0
    Object.assign(form, {
      identifierPrompt: detail.identifier_prompt ?? null,
      title: detail.title,
      description: detail.description ?? '',
      logo: detail.logo ?? '',
      rule_type: detail.rule_type,
      visibility: detail.visibility ?? 'listed',
      start: new Date(detail.start_time).getTime(),
      end: new Date(detail.end_time).getTime(),
      regStart: new Date(detail.register_start_time).getTime(),
      regEnd: new Date(detail.register_end_time).getTime(),
      freezeAt: detail.freeze_time ? new Date(detail.freeze_time).getTime() : null,
    } satisfies Partial<ContestBasicFormState>)
    baseline.value = JSON.stringify(formPayload())
  } catch (error) {
    loadFailed.value = true
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.push(listPath.value)
  } finally {
    loading.value = false
  }
})

/** 保存并下一步：持久化比赛（新建则先创建），成功后进入编排题目页 */
async function goNext(): Promise<void> {
  const body = payload.value
  if (!canSave.value || body === null) return
  saving.value = true
  try {
    let targetId: string
    if (editingId.value) {
      targetId = editingId.value
      await (teamId.value
        ? updateTeamContest(teamId.value, targetId, body)
        : updateContest(targetId, body))
    } else {
      const created = await (teamId.value
        ? createTeamContest(teamId.value, { ...body, problems: [] })
        : createContest({ ...body, problems: [] }))
      targetId = created.id
    }

    baseline.value = JSON.stringify(body)
    message.success(t('common.success'))
    if (props.embedded) {
      emit('saved')
      return
    }
    const target = arrangePath(targetId)
    // 新建用 replace：防止后退回到创建页重复建赛
    if (editingId.value) await router.push(target)
    else await router.replace(target)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    saving.value = false
  }
}

function cancelWizard(): void {
  if (saving.value) return
  void router.push(listPath.value)
}
</script>

<template>
  <div class="mx-auto flex w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col"
    :class="embedded ? 'pb-6' : 'min-h-full px-4 pb-12 pt-4 sm:px-6'">
    <header v-if="!embedded" class="flex flex-wrap items-center gap-2">
      <h1 class="text-xl font-semibold leading-tight tracking-tight">
        {{ editingId ? t('contests.list.editTitle') : t('contests.list.createTitle') }}
      </h1>
      <span class="text-[12px] font-medium text-muted-foreground">1 / 2</span>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button type="button" variant="outline" :disabled="saving" @click="cancelWizard">
          {{ t('action.cancel') }}
        </Button>
        <Skeleton v-if="loading" class="h-9 w-20" />
        <Button v-else-if="canManage" type="submit" :form="formId" :disabled="!canSave" :aria-busy="saving">
          <PageActionLabel :loading="saving">{{ t('contests.wizard.next') }}</PageActionLabel>
        </Button>
      </div>
    </header>

    <ContestManagementSkeleton v-if="loading" variant="form" :embedded="embedded" />

    <!-- 无卡片表单：分区标题 + 细分隔线 + 字段说明，仿 shadcn 设置页 -->
    <form v-else-if="!loadFailed" :id="formId" class="mt-5 space-y-8" @submit.prevent="goNext">
      <ContestBasicFields
        :form="form"
        :identifier-locked="identifierLocked"
        :required-hint="t('contests.wizard.requiredHint')"
        :title-hint="t('contests.wizard.titleHint')"
        :rule-hint="t('contests.wizard.ruleHint')"
        :time-hint="t('contests.wizard.timeHint')"
      >
        <template v-if="embedded" #actions>
          <Button v-if="canManage" class="ml-auto" type="submit" :disabled="!canSave" :aria-busy="saving">
            <PageActionLabel :loading="saving">{{ t('action.save') }}</PageActionLabel>
          </Button>
        </template>
      </ContestBasicFields>
    </form>

    <p
      v-if="!loading && form.visibility === 'unlisted'"
      class="mt-4 text-sm text-muted-foreground"
    >
      {{ t('contests.invite.saveFirst') }}
    </p>
  </div>
</template>