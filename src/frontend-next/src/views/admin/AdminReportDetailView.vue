<script setup lang="ts">
/**
 * 查看原帖（/admin/reports/:id/content）：只展示被举报的原始内容，不混入举报信息。
 * - 题解 / 广场内容：原文 + 评论区；
 * - 评论：上层所属原文 + 被举报评论 + 其他评论。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { adminGetReport } from '@/api/admin'
import {
  adminGetComment,
  adminGetPlazaPost,
  adminGetSolution,
} from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import CommentThread from '@/components/community/CommentThreadAsync'
import PrivateContent from '@/views/inbox/PrivateContent.vue'
import { message } from '@/utils/feedback'
import type {
  AdminPlazaPostDetail,
  AdminSolutionDetail,
  CommentAdminContext,
  CommentTargetType,
  Report,
} from '@/types'
import AdminPlazaPostContent from './community-components/AdminPlazaPostContent.vue'
import AdminSolutionContent from './community-components/AdminSolutionContent.vue'

const route = useRoute()
const { t } = useI18n()
const reportId = String(route.params.id)

const report = ref<Report | null>(null)
const targetSolution = ref<AdminSolutionDetail | null>(null)
const targetPlazaPost = ref<AdminPlazaPostDetail | null>(null)
const targetComment = ref<CommentAdminContext | null>(null)
const ownerSolution = ref<AdminSolutionDetail | null>(null)
const ownerPlazaPost = ref<AdminPlazaPostDetail | null>(null)
const targetMissing = ref(false)
const loading = ref(false)
/** 举报评论只会挂在题解 / 广场内容下；收敛为评论区组件要求的联合类型 */
const commentThreadTargetType = computed<CommentTargetType>(() =>
  targetComment.value?.target_type === 'plaza_post' ? 'plaza_post' : 'solution',
)

async function loadTarget(current: Report): Promise<void> {
  targetSolution.value = null
  targetPlazaPost.value = null
  targetComment.value = null
  ownerSolution.value = null
  ownerPlazaPost.value = null
  targetMissing.value = false
  try {
    if (current.target_type === 'solution') {
      targetSolution.value = await adminGetSolution(current.target_id)
    } else if (current.target_type === 'plaza_post') {
      targetPlazaPost.value = await adminGetPlazaPost(current.target_id)
    } else if (current.target_type === 'comment') {
      const comment = await adminGetComment(current.target_id)
      targetComment.value = comment
      if (comment.target_type === 'solution') {
        ownerSolution.value = await adminGetSolution(comment.target_id)
      } else if (comment.target_type === 'plaza_post') {
        ownerPlazaPost.value = await adminGetPlazaPost(comment.target_id)
      }
    }
  } catch {
    targetMissing.value = true
  }
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const current = await adminGetReport(reportId)
    report.value = current
    await loadTarget(current)
  } catch (error) {
    report.value = null
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <PageShell :title="t('admin.reports.viewTarget')">
    <div v-if="loading" class="grid h-[320px] place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="!report" class="grid h-[320px] place-items-center">
      <EmptyState :icon="FileQuestion" :text="t('admin.reports.detailMissing')" />
    </div>

    <div v-else-if="targetMissing" class="grid h-[320px] place-items-center">
      <EmptyState :icon="FileQuestion" :text="t('admin.reports.targetMissing')" />
    </div>

    <div v-else class="space-y-6">
      <section v-if="report.target_type === 'message'" class="space-y-3">
        <h2 class="font-semibold">{{ t('dictionary.reportType.message') }}</h2>
        <PrivateContent
          v-if="report.message_image_count != null && report.target_summary"
          :id="report.id"
          :count="report.message_image_count"
          :content="report.target_summary"
          report
        />
        <p v-else>{{ t('admin.reports.targetMissing') }}</p>
      </section>
      <section v-else-if="targetSolution">
        <AdminSolutionContent :solution="targetSolution" />
      </section>

      <section v-else-if="targetPlazaPost">
        <AdminPlazaPostContent :share="targetPlazaPost" />
      </section>

      <template v-else-if="targetComment">
        <section v-if="ownerSolution">
          <AdminSolutionContent :solution="ownerSolution" :show-comments="false" />
        </section>
        <section v-else-if="ownerPlazaPost">
          <AdminPlazaPostContent :share="ownerPlazaPost" :show-comments="false" />
        </section>
        <div
          v-else
          class="rounded-xl border border-border px-5 py-4 text-[13px] text-muted-foreground"
        >
          {{ t('admin.reports.targetMissing') }}
        </div>

        <section v-if="ownerSolution || ownerPlazaPost">
          <CommentThread
            :target-type="commentThreadTargetType"
            :target-id="targetComment.target_id"
            :pin-comment-id="report.target_id"
            admin-mode
            flat
          />
        </section>
      </template>

      <div v-else-if="report.target_type === 'problem'" class="space-y-3">
        <p class="text-[13px] text-muted-foreground">
          {{ t('admin.reports.targetUnsupported') }}
        </p>
        <RouterLink
          :to="`/admin/reports/problems/${report.target_id}/preview`"
          class="text-[13px] text-brand hover:underline"
        >
          {{ t('admin.reports.openProblem') }}
        </RouterLink>
      </div>

      <div v-else class="grid place-items-center py-10">
        <EmptyState :icon="FileQuestion" :text="t('admin.reports.targetUnsupported')" />
      </div>
    </div>
  </PageShell>
</template>