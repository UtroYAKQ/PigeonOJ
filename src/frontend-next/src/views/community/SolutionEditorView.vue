<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { createSolution, getEditorial, getSolution, updateSolution } from '@/api/community'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { message } from '@/utils/feedback'
import { useSolutionContext } from './useSolutionContext'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const { problemId, solutionsBase, fallback } = useSolutionContext()
const contestId = computed(() =>
  route.params.cid ? String(route.params.cid) : undefined,
)

const solutionId = route.params.solutionId ? String(route.params.solutionId) : null
const isEdit = computed(() => solutionId !== null)
const loading = ref(true)
const allowed = ref(false)
const saving = ref(false)
const form = reactive({ title: '', content: '' })

async function loadEditor(): Promise<void> {
  try {
    if (route.params.teamId) {
      message.error(t('problems.solutions.readOnly'))
      void router.replace(fallback.value)
      return
    }
    if (solutionId) {
      const solution = await getSolution(solutionId, contestId.value)
      if (!solution.can_edit) {
        message.error(t('problems.solutions.readOnly'))
        void router.replace(fallback.value)
        return
      }
      form.title = solution.title
      form.content = solution.content
    } else {
      const editorial = await getEditorial(problemId.value, contestId.value)
      if (!editorial.can_create_solution) {
        message.error(t('problems.solutions.readOnly'))
        void router.replace(fallback.value)
        return
      }
    }
    allowed.value = true
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.replace(fallback.value)
  } finally {
    loading.value = false
  }
}

async function submit(): Promise<void> {
  if (!allowed.value) return
  if (!form.title.trim()) {
    message.warning(t('problems.solutions.titleRequired'))
    return
  }
  if (!form.content.trim()) {
    message.warning(t('problems.solutions.contentRequired'))
    return
  }
  saving.value = true
  try {
    const payload = { title: form.title.trim(), content: form.content }
    const solution = isEdit.value && solutionId
      ? await updateSolution(solutionId, payload)
      : await createSolution(problemId.value, payload)
    message.success(t('common.success'))
    void router.replace(`${solutionsBase.value}/${solution.id}`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(loadEditor)
</script>

<template>
  <PageShell width="narrow" :fill="loading">
    <template #title>
      <h1 class="text-xl font-semibold leading-tight tracking-tight">
        {{ isEdit ? t('problems.solutions.editTitle') : t('problems.solutions.createTitle') }}
      </h1>
    </template>
    <template #actions>

      <Button size="sm" :disabled="!allowed || saving || loading" @click="submit">
        <Loader2 v-if="saving" class="size-4 animate-spin" />
        {{ t('problems.solutions.publish') }}
      </Button>
    </template>

    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="allowed" class="grid gap-4">
      <div class="grid gap-1.5">
        <Label for="solution-title" class="text-[13px]">
          {{ t('problems.solutions.titleLabel') }}
          <span class="text-destructive" aria-hidden="true">*</span>
        </Label>
        <Input
          id="solution-title"
          v-model="form.title"
          maxlength="255"
          class="h-9 text-[13px]"
          :placeholder="t('problems.solutions.titlePlaceholder')"
        />
      </div>
      <div class="grid gap-1.5">
        <Label class="text-[13px]">{{ t('problems.solutions.contentLabel') }}</Label>
        <MarkdownEditor
          v-model="form.content"
          min-height="480px"
          :placeholder="t('problems.solutions.contentPlaceholder')"
        />
      </div>
    </div>
  </PageShell>
</template>