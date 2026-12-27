<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
import { computed, ref } from 'vue'

import { ChevronDown, ChevronRight, Loader2, NotebookPen } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import ToneBadge from '@/components/common/ToneBadge.vue'
import { TONE_TEXT_CLASSES } from '@/components/common/tone'
import { Button } from '@/components/ui/button'
import { problemStatusLabelKey, problemStatusTone } from '@/constants/problemStatus'
import type { ProblemMetadata } from '@/types'

const props = defineProps<{
  problem: ProblemMetadata
  showTitle?: boolean
  /** 仅管理上下文展示题库本身的可见性策略。 */
  showVisibility?: boolean
  /** Authoring lifecycle is meaningful only when editing or verifying a problem. */
  showAuthoringStatus?: boolean
  showReverifyTag?: boolean
  bookmarkable?: boolean
  bookmarked?: boolean
  bookmarking?: boolean
}>()

const emit = defineEmits<{ 'toggle-bookmark': [] }>()

const { t } = useI18n()

const statusVisible = computed(
  () => Boolean(props.showAuthoringStatus && props.problem.status),
)
const statusTone = computed(() => problemStatusTone(props.problem.status, 'warning'))
const passRate = computed(() => {
  const total = props.problem.submission_count ?? 0
  if (!total) return null
  return `${Math.round(((props.problem.accepted_count ?? 0) / total) * 100)}%`
})

/** 标签显隐：每个浏览器本地记住偏好，默认隐藏，满足不同用户的阅读习惯 */
const TAGS_VISIBLE_KEY = 'pigeonoj.problems.tagsVisible'

function loadTagsVisible(): boolean {
  try {
    return localStorage.getItem(TAGS_VISIBLE_KEY) === '1'
  } catch {
    return false
  }
}

const tagsVisible = ref(loadTagsVisible())

function toggleTags(): void {
  tagsVisible.value = !tagsVisible.value
  try {
    localStorage.setItem(TAGS_VISIBLE_KEY, tagsVisible.value ? '1' : '0')
  } catch {
    /* 持久化不可用时仅保留当前会话 */
  }
}
</script>

<template>
  <div class="space-y-2.5">
    <h2 v-if="showTitle" class="text-[19px] font-semibold leading-snug tracking-tight">
      {{ problem.title }}
    </h2>

    <div class="flex flex-wrap items-center gap-x-4 gap-y-2 text-[12px] text-muted-foreground">
      <span class="tabular-nums">{{ problem.time_limit_ms }} ms</span>
      <span class="tabular-nums">{{ problem.memory_limit_mb }} MB</span>
      <span v-if="problem.difficulty !== null && problem.difficulty !== undefined">
        {{ t('problems.list.difficulty') }} {{ problem.difficulty }}
      </span>
      <span v-if="passRate">{{ t('problems.list.passRate') }} {{ passRate }}</span>
      <ToneBadge
        v-if="statusVisible && problem.status"
        :tone="statusTone"
        :label="t(problemStatusLabelKey[problem.status] ?? problem.status)"
      />
      <ToneBadge
        v-if="showVisibility && problem.visibility && problem.visibility !== 'public'"
        tone="info"
        :label="t(`problems.visibility.${problem.visibility}`)"
      />
      <ToneBadge
        v-if="showReverifyTag && problem.needs_reverification"
        tone="warning"
        :label="t('problems.preview.needsReverification')"
      />
      <slot name="details" />
    </div>

    <div v-if="problem.tags?.length || bookmarkable" class="space-y-1.5">
      <div class="flex items-center gap-1">
        <TooltipHint v-if="problem.tags?.length" :text="tagsVisible ? t('problems.detail.hideTags') : t('problems.detail.showTags')">
          <Button
            variant="ghost"
            size="xs"
            class="-ml-1 justify-start text-[12px] text-muted-foreground hover:text-foreground"
            :aria-label="tagsVisible ? t('problems.detail.hideTags') : t('problems.detail.showTags')"
            @click="toggleTags"
          >
            <ChevronDown v-if="tagsVisible" class="size-3.5" aria-hidden="true" />
            <ChevronRight v-else class="size-3.5" aria-hidden="true" />
            {{ tagsVisible ? t('problems.detail.hideTags') : t('problems.detail.showTags') }}
          </Button>
        </TooltipHint>
        <TooltipHint v-if="bookmarkable" :text="bookmarked ? t('problems.detail.bookmarked') : t('problems.detail.bookmark')">
          <span class="inline-flex">
            <Button
              variant="ghost"
              size="xs"
              class="px-1.5 text-muted-foreground"
              :disabled="bookmarking"
              :aria-label="t('wrongBook.title')"
              :aria-pressed="Boolean(bookmarked)"
              :aria-busy="Boolean(bookmarking)"
              @click="emit('toggle-bookmark')"
            >
              <Loader2 v-if="bookmarking" class="size-3.5 animate-spin" aria-hidden="true" />
              <NotebookPen v-else class="size-3.5" :class="bookmarked ? TONE_TEXT_CLASSES.primary : undefined" aria-hidden="true" />
            </Button>
          </span>
        </TooltipHint>
      </div>
      <div v-if="problem.tags?.length && tagsVisible" class="flex flex-wrap gap-1.5">
        <span
          v-for="tag in problem.tags"
          :key="tag.id"
          class="inline-flex h-5 items-center rounded-md border border-border px-1.5 text-[11.5px] text-muted-foreground"
          :style="tag.color ? { borderColor: `${tag.color}55`, color: tag.color } : undefined"
        >
          {{ tag.name }}
        </span>
      </div>
    </div>
  </div>
</template>
