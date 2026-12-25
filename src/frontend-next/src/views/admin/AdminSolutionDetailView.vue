<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
/**
 * 题解管理详情页（/admin/solutions/:id）：正文 + 评论区治理，替代原列表内弹窗预览。
 */
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { adminGetSolution, adminSetSolutionStatus } from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import { Button } from '@/components/ui/button'
import { confirmDialog, message } from '@/utils/feedback'
import type { AdminSolutionDetail } from '@/types'
import AdminSolutionContent from './community-components/AdminSolutionContent.vue'

const route = useRoute()
const { t } = useI18n()

const solutionId = String(route.params.id)
const solution = ref<AdminSolutionDetail | null>(null)
useNavigationCrumbTitle(() => solution.value?.title)
const loading = ref(false)
const saving = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    solution.value = await adminGetSolution(solutionId)
  } catch (error) {
    solution.value = null
    message.error(error instanceof Error ? error.message : t('admin.solutions.previewNotFound'))
  } finally {
    loading.value = false
  }
}

async function toggleStatus(): Promise<void> {
  const current = solution.value
  if (!current || saving.value) return
  const next = current.status === 'published' ? 'removed' : 'published'
  if (next === 'removed') {
    const ok = await confirmDialog({
      title: t('admin.solutions.removeTitle'),
      content: t('admin.solutions.removeConfirm', { title: current.title }),
      positiveText: t('admin.solutions.remove'),
      negativeText: t('action.cancel'),
      danger: true,
    })
    if (!ok) return
  }
  saving.value = true
  try {
    await adminSetSolutionStatus(current.id, next)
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
  <PageShell :title="solution?.title ?? t('admin.solutions.detailTitle')" :fill="loading || !solution">
    <template #actions>
      <Button
        v-if="solution"
        :variant="solution.status === 'published' ? 'destructive' : 'outline'"
        size="sm"
        :disabled="saving"
        @click="toggleStatus"
      >
        <Loader2 v-if="saving" class="size-4 animate-spin" />
        {{
          solution.status === 'published'
            ? t('admin.solutions.remove')
            : t('admin.solutions.restore')
        }}
      </Button>
    </template>

    <div v-if="loading" class="list-empty" role="status">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <AdminSolutionContent v-else-if="solution" :solution="solution" />

    <div v-else class="list-empty">
      <EmptyState :icon="FileQuestion" :text="t('admin.solutions.previewNotFound')" />
    </div>
  </PageShell>
</template>