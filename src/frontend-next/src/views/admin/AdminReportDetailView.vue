<script setup lang="ts">
/**
 * 举报详情页（/admin/reports/:id）：举报信息 + 被举报内容（题解 / 代码分享 / 评论等）。
 * 内容页与管理台详情页共用展示组件，评论区可在同一页面治理。
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { adminGetReport } from '@/api/admin'
import {
  adminGetCodeShare,
  adminGetComment,
  adminGetSolution,
} from '@/api/community'
import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import CommentContent from '@/components/community/CommentContent.vue'
import { Button } from '@/components/ui/button'
import { REPORT_STATUS, REPORT_TYPE } from '@/constants/dict'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type {
  AdminCodeShareDetail,
  AdminSolutionDetail,
  CommentAdminContext,
  Report,
} from '@/types'
import AdminCodeShareContent from './community-components/AdminCodeShareContent.vue'
import AdminSolutionContent from './community-components/AdminSolutionContent.vue'
import ReportHandleDialog from './report-components/ReportHandleDialog.vue'

const route = useRoute()
const { t } = useI18n()

const reportId = String(route.params.id)
const report = ref<Report | null>(null)
const targetSolution = ref<AdminSolutionDetail | null>(null)
const targetCodeShare = ref<AdminCodeShareDetail | null>(null)
const targetComment = ref<CommentAdminContext | null>(null)
const targetMissing = ref(false)
const loading = ref(false)
const handleOpen = ref(false)

const PREVIEWABLE_TYPES = new Set(['solution', 'code_share', 'comment'])

const typeLabel = computed(() =>
  report.value ? (REPORT_TYPE[report.value.target_type] ?? report.value.target_type) : '',
)

const typeTone = computed(() => {
  const type = report.value?.target_type
  return type === 'comment' ? 'info' : type === 'post' ? 'warning' : 'primary'
})

const statusMeta = computed(() =>
  report.value ? REPORT_STATUS[report.value.status] : undefined,
)

const commentOwnerPath = computed(() => {
  const comment = targetComment.value
  if (!comment) return null
  if (comment.target_type === 'solution') return `/admin/solutions/${comment.target_id}`
  if (comment.target_type === 'code_share') return `/admin/codes/${comment.target_id}`
  return null
})

async function loadTarget(current: Report): Promise<void> {
  targetSolution.value = null
  targetCodeShare.value = null
  targetComment.value = null
  targetMissing.value = false
  if (!PREVIEWABLE_TYPES.has(current.target_type)) return
  try {
    if (current.target_type === 'solution') {
      targetSolution.value = await adminGetSolution(current.target_id)
    } else if (current.target_type === 'code_share') {
      targetCodeShare.value = await adminGetCodeShare(current.target_id)
    } else {
      targetComment.value = await adminGetComment(current.target_id)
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
  <PageShell :title="t('admin.reports.detailTitle')">
    <template #actions>
      <Button v-if="report?.status === 'pending'" size="sm" @click="handleOpen = true">
        {{ t('action.handle') }}
      </Button>
    </template>

    <div v-if="loading" class="grid h-[320px] place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <div v-else-if="!report" class="grid h-[320px] place-items-center">
      <EmptyState :icon="FileQuestion" :text="t('admin.reports.detailMissing')" />
    </div>

    <div v-else class="space-y-8">
      <section>
        <h2 class="text-lg font-medium">{{ t('admin.reports.reportInfo') }}</h2>
        <div class="my-5 h-px bg-border" role="separator" />
        <dl class="grid gap-x-6 gap-y-4 text-[13px] sm:grid-cols-2">
          <div class="flex items-center gap-3">
            <dt class="w-16 shrink-0 text-muted-foreground">{{ t('admin.reports.type') }}</dt>
            <dd>
              <ToneBadge :tone="typeTone" :label="typeLabel" />
            </dd>
          </div>
          <div class="flex items-center gap-3">
            <dt class="w-16 shrink-0 text-muted-foreground">{{ t('admin.reports.status') }}</dt>
            <dd>
              <ToneBadge
                :tone="statusMeta?.tag ?? 'info'"
                :label="statusMeta?.label ?? report.status"
              />
            </dd>
          </div>
          <div class="flex items-center gap-3">
            <dt class="w-16 shrink-0 text-muted-foreground">{{ t('admin.reports.reporter') }}</dt>
            <dd>{{ report.reporter_nickname }}</dd>
          </div>
          <div class="flex items-center gap-3">
            <dt class="w-16 shrink-0 text-muted-foreground">
              {{ t('admin.reports.createdAt') }}
            </dt>
            <dd>{{ formatDateTime(report.created_at) }}</dd>
          </div>
          <div v-if="report.handled_at" class="flex items-center gap-3">
            <dt class="w-16 shrink-0 text-muted-foreground">
              {{ t('admin.reports.handledAt') }}
            </dt>
            <dd>{{ formatDateTime(report.handled_at) }}</dd>
          </div>
          <div class="flex items-start gap-3 sm:col-span-2">
            <dt class="w-16 shrink-0 text-muted-foreground">{{ t('admin.reports.reason') }}</dt>
            <dd class="min-w-0 flex-1">
              <CommentContent :source="report.reason" />
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 class="text-lg font-medium">{{ t('admin.reports.targetContent') }}</h2>
        <p class="mt-1 text-sm leading-5 text-muted-foreground">
          {{ report.target_summary ?? report.target_id }}
        </p>
        <div class="my-5 h-px bg-border" role="separator" />

        <AdminSolutionContent v-if="targetSolution" :solution="targetSolution" />

        <AdminCodeShareContent v-else-if="targetCodeShare" :share="targetCodeShare" />

        <div v-else-if="targetComment" class="space-y-4">
          <div class="flex flex-wrap items-center gap-2">
            <ToneBadge
              v-if="targetComment.is_deleted"
              tone="default"
              :label="t('community.comment.deletedTag')"
            />
            <span class="text-[12px] text-muted-foreground">
              {{ formatDateTime(targetComment.created_at) }}
            </span>
          </div>
          <CommentContent
            v-if="targetComment.content != null"
            :source="targetComment.content"
          />
          <p v-else class="text-[13px] italic text-muted-foreground">
            {{ t('community.comment.deletedContent') }}
          </p>
          <p class="flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
            <span>{{ t('admin.reports.commentOwner') }}：{{ targetComment.target_type }}</span>
            <RouterLink
              v-if="commentOwnerPath"
              :to="commentOwnerPath"
              class="text-brand hover:underline"
            >
              {{ t('admin.reports.openOwner') }}
            </RouterLink>
          </p>
        </div>

        <div v-else-if="targetMissing" class="grid place-items-center py-10">
          <EmptyState :icon="FileQuestion" :text="t('admin.reports.targetMissing')" />
        </div>

        <div v-else class="space-y-3">
          <p class="text-[13px] text-muted-foreground">
            {{ t('admin.reports.targetUnsupported') }}
          </p>
          <RouterLink
            v-if="report.target_type === 'problem'"
            :to="`/problems/${report.target_id}`"
            class="text-[13px] text-brand hover:underline"
          >
            {{ t('admin.reports.openProblem') }}
          </RouterLink>
        </div>
      </section>
    </div>

    <ReportHandleDialog v-model:open="handleOpen" :report="report" @done="load" />
  </PageShell>
</template>