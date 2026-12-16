<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import EmptyState from '@/components/common/EmptyState.vue'
import PageShell from '@/components/common/PageShell.vue'
import RefreshButton from '@/components/common/RefreshButton.vue'
import SubmissionResult from '@/components/submission/SubmissionResult.vue'
import type { Submission } from '@/types'

const props = withDefaults(
  defineProps<{
    submission: Submission | null
    loading: boolean
    pollingStopped?: boolean
    refreshing?: boolean
  }>(),
  { pollingStopped: false, refreshing: false },
)

const emit = defineEmits<{ refresh: [] }>()
const { t } = useI18n()
const pageTitle = computed(() =>
  props.submission?.problem_title
    ? `${props.submission.problem_title} · ${t('problems.submission.title')}`
    : t('problems.submission.title'),
)

// 高亮器与常用语言和提交接口并行预热，避免代码返回后才开始下载
void import('@/components/ui/code-block/highlighter').then(({ preloadCodeHighlighting }) =>
  preloadCodeHighlighting(['cpp']),
)
</script>

<template>
  <PageShell
    :title="pageTitle"
    :description="t('problems.submission.description')"
    :fill="!submission"
  >
    <div v-if="loading && !submission" class="grid min-h-[320px] flex-1 place-items-center">
      <Loader2 class="size-6 animate-spin text-muted-foreground" />
    </div>

    <SubmissionResult
      v-else-if="submission"
      :submission="submission"
      :polling-stopped="pollingStopped"
    >
      <template #status-actions>
        <RefreshButton
          :loading="refreshing"
          :label="t('action.refresh')"
          @click="emit('refresh')"
        />
      </template>
    </SubmissionResult>

    <div v-else class="grid min-h-[320px] flex-1 place-items-center">
      <EmptyState :text="t('common.noData')" />
    </div>
  </PageShell>
</template>
