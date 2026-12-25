<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 广场内容管理详情页（/admin/plaza/:id）：说明 + 完整说明 + 评论区治理，
 * 替代原列表内弹窗预览（原弹窗只展示代码，看不到评论）。
 */
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2, RotateCcw, Trash2 } from '@lucide/vue'

import { adminGetPlazaPost, adminSetPlazaPostStatus } from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import { confirmDialog, message } from '@/utils/feedback'
import type { AdminPlazaPostDetail } from '@/types'
import PlazaPostDetailContent from '@/components/community/PlazaPostDetailContent.vue'

const route = useRoute()
const { t } = useI18n()

const shareId = String(route.params.id)
const share = ref<AdminPlazaPostDetail | null>(null)
useNavigationCrumbTitle(() => share.value?.title)
const loading = ref(false)
const saving = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    share.value = await adminGetPlazaPost(shareId)
  } catch (error) {
    share.value = null
    message.error(error instanceof Error ? error.message : t('admin.plaza.previewNotFound'))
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
      title: t('admin.plaza.removeTitle'),
      content: t('admin.plaza.removeConfirm', { title: current.title }),
      positiveText: t('admin.solutions.remove'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok) return
  }
  saving.value = true
  try {
    await adminSetPlazaPostStatus(current.id, next)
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
  <PageShell :title="share ? undefined : t('admin.plaza.detailTitle')" :fill="loading || !share">
    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <PlazaPostDetailContent v-else-if="share" :post="share" admin-mode>
      <template #actions>
        <Button
          :variant="share.status === 'published' ? 'destructive' : 'outline'"
          size="sm"
          :disabled="saving"
          @click="toggleStatus"
        >
          <Loader2 v-if="saving" class="size-4 animate-spin" />
          <Trash2 v-else-if="share.status === 'published'" class="size-4" />
          <RotateCcw v-else class="size-4" />
          {{ share.status === 'published' ? t('admin.solutions.remove') : t('admin.solutions.restore') }}
        </Button>
      </template>
    </PlazaPostDetailContent>

    <div v-else class="list-empty">
      <EmptyState :icon="FileQuestion" :text="t('admin.plaza.previewNotFound')" />
    </div>
  </PageShell>
</template>
