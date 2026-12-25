<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { createSolution, getEditorial, getSolution, updateSolution } from '@/api/community'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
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
const baseline = ref<{ title: string; content: string } | null>(null)
useNavigationCrumbTitle(() => baseline.value?.title)
const unchanged = computed(() => baseline.value !== null && form.title.trim() === baseline.value.title && form.content === baseline.value.content)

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
      baseline.value = { title: solution.title.trim(), content: solution.content }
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
  if (!allowed.value || loading.value || saving.value || unchanged.value) return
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

      <div v-if="loading" aria-hidden="true" class="h-9 w-20 animate-pulse rounded-md bg-muted" />
      <Button v-else-if="allowed" :disabled="saving || unchanged" :aria-busy="saving" @click="submit">
        <PageActionLabel :loading="saving">{{ t('problems.solutions.publish') }}</PageActionLabel>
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