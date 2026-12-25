<script setup lang="ts">
import { useNavigationCrumbTitle } from '@/router/navigationCrumbTitles'
import UserProfileLink from '@/components/common/UserProfileLink.vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { FileQuestion, Loader2 } from '@lucide/vue'

import { deleteSolution, getSolution } from '@/api/community'
import CommentThread from '@/components/community/CommentThreadAsync'
import PostDetailActions from '@/components/community/PostDetailActions.vue'
import ReportDialog from '@/components/community/ReportDialog.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EmptyState from '@/components/common/EmptyState.vue'
import InlineNotice from '@/components/common/InlineNotice.vue'
import MarkdownView from '@/components/common/MarkdownView.vue'
import PageShell from '@/components/common/PageShell.vue'
import ToneBadge from '@/components/common/ToneBadge.vue'
import { confirmDialog, message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { SolutionDetail } from '@/types'
import { useSolutionContext } from './useSolutionContext'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const { solutionsBase, fallback } = useSolutionContext()

const solution = ref<SolutionDetail | null>(null)
useNavigationCrumbTitle(() => solution.value?.title)
const loading = ref(false)
const reportOpen = ref(false)

const solutionId = String(route.params.solutionId)
const contestId = computed(() =>
  route.params.cid ? String(route.params.cid) : undefined,
)
const removed = computed(() => solution.value?.status === 'removed')
const teamReadonly = computed(() => Boolean(route.params.teamId))
const canEdit = computed(() => !teamReadonly.value && solution.value?.can_edit === true)
const canRemove = computed(() => !teamReadonly.value && solution.value?.can_remove === true)
const canReport = computed(() => !teamReadonly.value && solution.value?.can_report === true)
const canViewComments = computed(() => solution.value?.can_view_comments === true)
const canComment = computed(() => !teamReadonly.value && solution.value?.can_comment === true)

async function load(): Promise<void> {
  loading.value = true
  try {
    solution.value = await getSolution(solutionId, contestId.value)
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('common.loadFailed'))
  } finally {
    loading.value = false
  }
}

function edit(): void {
  if (!canEdit.value) return
  void router.push(`${solutionsBase.value}/${solutionId}/edit`)
}

async function remove(): Promise<void> {
  if (!canRemove.value) return
  const ok = await confirmDialog({
    title: t('problems.solutions.deleteTitle'),
    content: t('problems.solutions.deleteConfirm'),
    positiveText: t('problems.solutions.deleteTitle'),
    negativeText: t('action.cancel'),
    danger: true,
  })
  if (!ok) return
  try {
    await deleteSolution(solutionId)
    message.success(t('common.success'))
    void router.push(fallback.value)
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
  <PageShell width="narrow" :fill="!solution">

    <div v-if="loading" class="list-empty">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <template v-else-if="solution">
      <article>
        <header class="border-b border-border pb-5">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="flex min-w-0 items-start gap-3">
              <UserProfileLink :user-id="solution.author.id" :nickname="solution.author.nickname" class="shrink-0">
                <BaseAvatar
                  kind="user"
                  :src="solution.author.avatar_url"
                  :name="solution.author.nickname"
                  :size="40"
                  class="mt-0.5"
                />
              </UserProfileLink>
              <div class="min-w-0">
                <h1 class="break-words text-[20px] font-semibold leading-tight tracking-tight">
                  {{ solution.title }}
                </h1>
                <div class="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px] text-muted-foreground">
                  <UserProfileLink
                    :user-id="solution.author.id"
                    :nickname="solution.author.nickname"
                    class="transition-colors hover:text-primary"
                  />
                  <span aria-hidden="true">·</span>
                  <time :datetime="solution.updated_at" class="whitespace-nowrap">
                    {{ t('problems.solutions.editedAt', { time: formatDateTime(solution.updated_at) }) }}
                  </time>
                  <PostDetailActions
                    :can-report="canReport"
                    :can-remove="canRemove"
                    :remove-label="t('problems.solutions.deleteTitle')"
                    :edit-label="canEdit ? t('action.edit') : undefined"
                    @report="reportOpen = true"
                    @remove="remove"
                    @edit="edit"
                  />
                  <ToneBadge
                    v-if="removed"
                    tone="default"
                    :label="t('problems.solutions.status.removed')"
                  />
                </div>
              </div>
            </div>
          </div>
        </header>

        <div class="py-6">
          <InlineNotice v-if="removed" tone="warning" class="mb-4">
            {{ t('problems.solutions.removedLocked') }}
          </InlineNotice>
          <MarkdownView :source="solution.content" />
        </div>
      </article>

      <section v-if="canViewComments" class="border-t border-border">
        <CommentThread
          target-type="solution"
          :target-id="solution.id"
          :disabled="!canComment"
          :readonly="teamReadonly"
          flat
        />
      </section>

      <ReportDialog v-if="canReport" v-model:open="reportOpen" target-type="solution" :target-id="solution.id" />
    </template>

    <div v-else class="list-empty">
      <EmptyState :icon="FileQuestion" :text="t('admin.solutions.previewNotFound')" />
    </div>
  </PageShell>
</template>