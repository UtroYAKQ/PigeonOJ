<script setup lang="ts">
/**
 * 代码分享管理详情页（/admin/codes/:id）：说明 + 完整代码 + 评论区治理，
 * 替代原列表内弹窗预览（原弹窗只展示代码，看不到评论）。
 */
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { adminGetCodeShare, adminSetCodeShareStatus } from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import { confirmDialog, message } from '@/utils/feedback'
import type { AdminCodeShareDetail } from '@/types'
import AdminCodeShareContent from './community-components/AdminCodeShareContent.vue'

const route = useRoute()
const { t } = useI18n()

const shareId = String(route.params.id)
const share = ref<AdminCodeShareDetail | null>(null)
const loading = ref(false)
const saving = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    share.value = await adminGetCodeShare(shareId)
  } catch (error) {
    share.value = null
    message.error(error instanceof Error ? error.message : t('admin.codes.previewNotFound'))
  } finally {
    loading.value = false
  }
}

async function toggleStatus(): Promise<void> {
  const current = share.value
  if (!current || saving.value) return
  const next = current.status === 'published' ? 'removed' : 'published'
  if (next === 'removed') {
    const ok = await confirmDialog({
      title: t('admin.codes.removeTitle'),
      content: t('admin.codes.removeConfirm', { title: current.title }),
      positiveText: t('admin.solutions.remove'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok) return
  }
  saving.value = true
  try {
    await adminSetCodeShareStatus(current.id, next)
    message.success(t('common.success'))
    await load()
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>

<template>
  <PageShell :title="share?.title ?? t('admin.codes.detailTitle')">
    <template #actions>
      <Button
        v-if="share"
        :variant="share.status === 'published' ? 'destructive' : 'outline'"
        size="sm"
        :disabled="saving"
        @click="toggleStatus"
      >
        <Loader2 v-if="saving" class="size-4 animate-spin" />
        {{ share.status === 'published' ? t('admin.solutions.remove') : t('admin.solutions.restore') }}
      </Button>
    </template>

    <div v-if="loading" class="grid h-[320px] place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <AdminCodeShareContent v-else-if="share" :share="share" />

    <div v-else class="grid h-[320px] place-items-center">
      <EmptyState :icon="FileQuestion" :text="t('admin.codes.previewNotFound')" />
    </div>
  </PageShell>
</template>