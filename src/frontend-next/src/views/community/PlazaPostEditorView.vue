<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { createPlazaPost, getPlazaPost, updatePlazaPost } from '@/api/community'
import InlineNotice from '@/components/common/InlineNotice.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import PageActionLabel from '@/components/common/PageActionLabel.vue'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useUserStore } from '@/stores/user'
import { postPath, postFallback } from '@/router/contextNavigation'
import { message } from '@/utils/feedback'
import { trimMarkdownSource } from '@/utils/markdownSource'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const shareId = route.params.id ? String(route.params.id) : null
const isEdit = computed(() => shareId !== null)
const loading = ref(isEdit.value)
const allowed = ref(!isEdit.value)
const saving = ref(false)
const removed = ref(false)
const form = reactive({
  title: '',
  description: '',
})
const baseline = ref<{ title: string; description: string } | null>(null)
useNavigationCrumbTitle(() => baseline.value?.title)
const unchanged = computed(() => baseline.value !== null && form.title.trim() === baseline.value.title && trimMarkdownSource(form.description) === baseline.value.description)

async function loadExisting(): Promise<void> {
  if (!shareId) return
  loading.value = true
  try {
    const share = await getPlazaPost(shareId)
    if (share.author.id !== userStore.user?.id) {
      message.error(t('plaza.notOwner'))
      void router.replace(postFallback(route))
      return
    }
    form.title = share.title
    form.description = share.description ?? ''
    removed.value = share.status === 'removed'
    baseline.value = { title: form.title.trim(), description: trimMarkdownSource(form.description) }
    allowed.value = true
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.replace(postFallback(route))
  } finally {
    loading.value = false
  }
}

async function submit(): Promise<void> {
  if (!allowed.value || loading.value || saving.value || unchanged.value) return
  if (!form.title.trim()) {
    message.warning(t('plaza.titleRequired'))
    return
  }
  if (!form.description.trim()) {
    message.warning(t('plaza.descriptionRequired'))
    return
  }
  if (removed.value) {
    message.warning(t('plaza.removedLocked'))
    return
  }
  saving.value = true
  try {
    const payload = {
      title: form.title.trim(),
      description: trimMarkdownSource(form.description),
    }
    const share =
      isEdit.value && shareId
        ? await updatePlazaPost(shareId, payload)
        : await createPlazaPost(payload)
    message.success(t('common.success'))
    void router.replace(postPath(route, share.id))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(loadExisting)
</script>

<template>
  <PageShell fill>
    <template #title>
      <h1 class="text-xl font-semibold leading-tight tracking-tight">
        {{ isEdit ? t('plaza.editTitle') : t('plaza.createTitle') }}
      </h1>
    </template>
    <template #actions>
      <div v-if="loading" aria-hidden="true" class="h-9 w-20 animate-pulse rounded-md bg-muted" />
      <Button v-else-if="allowed" :disabled="saving || removed || unchanged" :aria-busy="saving" @click="submit">
        <PageActionLabel :loading="saving">{{ isEdit ? t('plaza.save') : t('plaza.publish') }}</PageActionLabel>
      </Button>
    </template>

    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="allowed" class="flex min-h-0 flex-1 flex-col gap-3 sm:gap-4">
      <InlineNotice v-if="removed" tone="warning" class="shrink-0">
        {{ t('plaza.removedLocked') }}
      </InlineNotice>

      <div class="grid shrink-0 gap-1.5">
        <Label for="plaza-title" class="text-[13px]">
          {{ t('plaza.titleLabel') }}
          <span class="text-destructive" aria-hidden="true">*</span>
        </Label>
        <Input
          id="plaza-title"
          v-model="form.title"
          maxlength="255"
          class="h-9 text-[13px]"
          :placeholder="t('plaza.titlePlaceholder')"
        />
      </div>

      <div class="flex min-h-0 flex-1 flex-col gap-1.5">
        <Label class="text-[13px]">{{ t('plaza.descriptionLabel') }}</Label>
        <MarkdownEditor
          v-model="form.description"
          fill
          :aria-label="t('plaza.descriptionLabel')"
          :placeholder="t('plaza.descriptionPlaceholder')"
        />
      </div>
    </div>
  </PageShell>
</template>