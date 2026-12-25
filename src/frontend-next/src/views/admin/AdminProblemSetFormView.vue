<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 题单新建 / 编辑信息页（管理后台共用）：元信息（标题 / 可见性）+ Markdown 介绍。
 * 题目编排走独立的题单详情页（/admin/problem-sets/:id）。
 * 创建成功 → 跳题单详情；编辑成功 → 返回详情页。
 */
import { computed, onMounted, reactive, ref, useId } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'
import { Skeleton } from '@/components/ui/skeleton'

import { createProblemSet, getProblemSet, updateProblemSet } from '@/api/problemSets'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'

import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { message } from '@/utils/feedback'
import type { ProblemSetDetail } from '@/types'

const formId = useId()
const route = useRoute()
const router = useRouter()
const { t } = useI18n()

/** 编辑模式：路由带 id */
const setId = computed(() => (route.params.id ? String(route.params.id) : null))
const isEdit = computed(() => setId.value !== null)
const loading = ref(isEdit.value)
const canManage = ref(!isEdit.value)
const baseline = ref('')
const loadedCrumbTitle = ref('')
useNavigationCrumbTitle(() => loadedCrumbTitle.value)
const submitting = ref(false)

const form = reactive({
  title: '',
  description: '',
  visibility: 'public' as 'public' | 'private',
})

const signature = () => JSON.stringify({ ...form, title: form.title.trim() })
const dirty = computed(() => !isEdit.value || signature() !== baseline.value)
const canSubmit = computed(() => canManage.value && !loading.value && !submitting.value && dirty.value)

function onVisibilityChange(value: unknown): void {
  form.visibility = String(value) === 'private' ? 'private' : 'public'
}

onMounted(async () => {
  if (!isEdit.value) return
  loading.value = true
  try {
    const detail: ProblemSetDetail = await getProblemSet(setId.value!)
    canManage.value = detail.can_manage && !detail.team_id && !detail.org_id
    if (!canManage.value) {
      void router.push('/admin/problem-sets')
      return
    }
    form.title = detail.title
    loadedCrumbTitle.value = detail.title
    form.description = detail.description ?? ''
    // 全站题单仅 public/private；团队分支值不会出现在管理端点，防御性兜底为 public
    form.visibility = detail.visibility === 'public' ? 'public' : 'private'
    baseline.value = signature()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.push('/admin/problem-sets')
  } finally {
    loading.value = false
  }
})

async function submit(): Promise<void> {
  if (!canSubmit.value) return
  if (!form.title.trim()) {
    message.warning(t('problemSets.list.titleRequired'))
    return
  }
  submitting.value = true
  try {
    if (isEdit.value) {
      await updateProblemSet(setId.value!, {
        title: form.title.trim(),
        description: form.description,
        visibility: form.visibility,
      })
      message.success(t('common.success'))
      await router.push(`/admin/problem-sets/${setId.value}`)
    } else {
      const created = await createProblemSet({
        title: form.title.trim(),
        description: form.description || undefined,
        visibility: form.visibility,
      })
      message.success(t('common.success'))
      // 新建用 replace：后退不会回到空白表单重复建题单
      await router.replace(`/admin/problem-sets/${created.id}`)
    }
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.saveFailed'))
  } finally {
    submitting.value = false
  }
}

function cancel(): void {
  if (submitting.value) return
  router.push(isEdit.value ? `/admin/problem-sets/${setId.value}` : '/admin/problem-sets')
}
</script>

<template>
  <div class="mx-auto flex min-h-full w-full max-w-[1200px] 2xl:max-w-[1680px] flex-col px-4 pb-12 pt-4 sm:px-6">
    <header class="flex flex-wrap items-end justify-between gap-3">
      <div class="min-w-0">
        <h1 class="text-xl font-semibold leading-tight tracking-tight">
          {{ isEdit ? t('problemSets.detail.editTitle') : t('problemSets.list.createTitle') }}
        </h1>
        <p class="mt-2 text-sm leading-5 text-muted-foreground">{{ t('problemSets.form.hint') }}</p>
      </div>
      <div class="ml-auto flex flex-wrap items-center justify-end gap-2">
        <Button type="button" variant="outline" :disabled="submitting" @click="cancel">
          {{ t('action.cancel') }}
        </Button>
        <Skeleton v-if="loading" aria-hidden="true" class="h-9 w-14" />
        <Button v-else-if="canManage" type="submit" :form="formId" :disabled="!canSubmit" :aria-busy="submitting">
          <PageActionLabel :loading="submitting">
            {{ isEdit ? t('action.save') : t('problemSets.form.createAction') }}
          </PageActionLabel>
        </Button>
      </div>
    </header>

    <div class="my-5 h-px bg-border" role="separator" />

    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <!-- 平铺无框表单：与新建题目页一致 -->
    <form v-else-if="canManage" :id="formId" class="space-y-8" @submit.prevent="submit">
      <section>
        <h2 class="text-lg font-medium">{{ t('problemSets.form.basicTitle') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ t('problemSets.form.basicHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <div class="space-y-8">
          <div class="grid gap-2">
            <div class="flex items-center justify-between">
              <Label for="problem-set-title" class="text-sm font-medium">
                {{ t('problemSets.list.titleLabel') }}
                <span class="text-destructive">*</span>
              </Label>
              <span class="text-[11px] tabular-nums text-muted-foreground">
                {{ form.title.length }}/128
              </span>
            </div>
            <Input
              id="problem-set-title"
              v-model="form.title"
              :maxlength="128"
              :placeholder="t('problemSets.form.titlePlaceholder')"
              class="h-10 text-sm"
            />
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ t('problemSets.form.titleHint') }}
            </p>
          </div>

          <div class="grid gap-2">
            <Label class="text-sm font-medium">{{ t('problemSets.list.visibility') }}</Label>
            <Select :model-value="form.visibility" @update:model-value="onVisibilityChange">
              <SelectTrigger
                class="h-10 w-full text-sm"
                :aria-label="t('problemSets.list.visibility')"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="public">
                  {{ t('problemSets.list.visibilityPublic') }}
                </SelectItem>
                <SelectItem value="private">
                  {{ t('problemSets.list.visibilityPrivate') }}
                </SelectItem>
              </SelectContent>
            </Select>
            <p class="text-[13px] leading-5 text-muted-foreground">
              {{ t('problemSets.form.visibilityTip') }}
            </p>
          </div>
        </div>
      </section>

      <section>
        <div class="h-px bg-border" role="separator" />
        <h2 class="pt-8 text-lg font-medium">{{ t('problemSets.list.descLabel') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ t('problemSets.form.descHint') }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />
        <MarkdownEditor
          v-model="form.description"
          min-height="320px"
          :placeholder="t('problemSets.form.descPlaceholder')"
        />
      </section>
    </form>
  </div>
</template>
