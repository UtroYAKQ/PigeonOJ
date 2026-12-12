<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { createPlazaPost, getPlazaPost, updatePlazaPost } from '@/api/community'
import InlineNotice from '@/components/common/InlineNotice.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const shareId = route.params.id ? String(route.params.id) : null
const isEdit = computed(() => shareId !== null)
const inUserCenter = computed(() => route.path.startsWith('/user/'))
const listPath = computed(() => (inUserCenter.value ? '/user/posts' : '/plaza'))
const detailPath = (id: string) => (inUserCenter.value ? `/user/posts/${id}` : `/plaza/${id}`)
const loading = ref(false)
const saving = ref(false)
const removed = ref(false)
const form = reactive({
  title: '',
  description: '',
})

async function loadExisting(): Promise<void> {
  if (!shareId) return
  loading.value = true
  try {
    const share = await getPlazaPost(shareId)
    if (share.author.id !== userStore.user?.id) {
      message.error(t('plaza.notOwner'))
      void router.replace(listPath.value)
      return
    }
    form.title = share.title
    form.description = share.description ?? ''
    removed.value = share.status === 'removed'
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
    void router.replace(listPath.value)
  } finally {
    loading.value = false
  }
}

async function submit(): Promise<void> {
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
      description: form.description.trim(),
    }
    const share =
      isEdit.value && shareId
        ? await updatePlazaPost(shareId, payload)
        : await createPlazaPost(payload)
    message.success(t('common.success'))
    void router.replace(`/plaza/${share.id}`)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(loadExisting)
</script>

<template>
  <PageShell>
    <template #title>
      <h1 class="text-xl font-semibold leading-tight tracking-tight">
        {{ isEdit ? t('plaza.editTitle') : t('plaza.createTitle') }}
      </h1>
    </template>
    <template #actions>
      <Button size="sm" :disabled="saving || loading || removed" @click="submit">
        <Loader2 v-if="saving" class="size-4 animate-spin" />
        {{ isEdit ? t('plaza.save') : t('plaza.publish') }}
      </Button>
    </template>

    <div v-if="loading" class="grid h-40 place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else class="flex min-h-0 flex-1 flex-col gap-4">
      <InlineNotice v-if="removed" tone="warning">
        {{ t('plaza.removedLocked') }}
      </InlineNotice>

      <div class="grid gap-1.5">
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
          min-height="max(360px, calc(100dvh - 260px))"
          :placeholder="t('plaza.descriptionPlaceholder')"
        />
      </div>
    </div>
  </PageShell>
</template>