<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { deletePlazaPost, getPlazaPost } from '@/api/community'

import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import PlazaPostDetailContent from '@/components/community/PlazaPostDetailContent.vue'
import PostDetailActions from '@/components/community/PostDetailActions.vue'
import ReportDialog from '@/components/community/ReportDialog.vue'

import { useUserStore } from '@/stores/user'
import { confirmDialog, message } from '@/utils/feedback'
import { postPath, postFallback } from '@/router/contextNavigation'
import { goBackOrFallback } from '@/utils/navigation'
import type { PlazaPostDetail } from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const share = ref<PlazaPostDetail | null>(null)
useNavigationCrumbTitle(() => share.value?.title)
const loading = ref(false)

const reportOpen = ref(false)

const shareId = String(route.params.id)
const isOwner = computed(() => share.value?.author.id === userStore.user?.id)
const canManage = computed(() => isOwner.value || userStore.isAdmin)
const removed = computed(() => share.value?.status === 'removed')

async function load(): Promise<void> {
  loading.value = true
  try {
    share.value = await getPlazaPost(shareId)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}


async function remove(): Promise<void> {
  const ok = await confirmDialog({
    title: t('plaza.deleteTitle'),
    content: t('plaza.deleteConfirm'),
    positiveText: t('plaza.deleteTitle'),
    negativeText: t('action.cancel'),
    danger: true,
  })
  if (!ok) return
  try {
    await deletePlazaPost(shareId)
    message.success(t('common.success'))
    goBackOrFallback(router, postFallback(route))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.operationFailed'))
  }
}

onMounted(() => {
  void import('@/components/community/CommentThread.vue')
  void load()
})
</script>

<template>
  <PageShell :fill="!share">
    <div v-if="loading" class="list-empty">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <template v-else-if="share">
      <PlazaPostDetailContent :post="share">
        <template #meta-actions>
          <PostDetailActions
            :can-report="userStore.isLoggedIn && !isOwner && !removed"
            :can-remove="canManage"
            :remove-label="t('plaza.deleteTitle')"
            :edit-label="isOwner && !removed ? t('plaza.edit') : undefined"
            @report="reportOpen = true"
            @remove="remove"
            @edit="router.push(`${postPath(route, share.id)}/edit`)"
          />
        </template>
      </PlazaPostDetailContent>

      <ReportDialog v-model:open="reportOpen" target-type="plaza_post" :target-id="share.id" />
    </template>

    <div v-else class="list-empty">
      <EmptyState :icon="FileQuestion" :text="t('admin.plaza.previewNotFound')" />
    </div>
  </PageShell>
</template>
