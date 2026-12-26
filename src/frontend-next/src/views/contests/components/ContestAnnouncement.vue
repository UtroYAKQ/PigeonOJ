<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useDocumentVisibility, useElementVisibility, useWindowFocus } from '@vueuse/core'
import { contestNoticeVersion, markContestNoticeSeen } from '@/composables/useContestNotice'
import { ChevronDown, Megaphone } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import MarkdownView from '@/components/common/MarkdownView.vue'
import { Card } from '@/components/ui/card'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    source: string | null | undefined
    updatedAt?: string | null
    collapsible?: boolean
    /** Mark only the real contest overview, never an unseen/hidden announcement. */
    contestId?: string
    accountId?: string
  }>(),
  { collapsible: false },
)

const { t } = useI18n()
const expanded = ref(false)
const canCollapse = computed(() => props.collapsible && (props.source?.length ?? 0) > 160)
const collapsed = computed(() => canCollapse.value && !expanded.value)
const hasContent = computed(() => (props.source ?? '').trim().length > 0)
const contentElement = ref<HTMLDivElement | null>(null)
const visible = useElementVisibility(contentElement)
const documentVisibility = useDocumentVisibility()
const focused = useWindowFocus()
const version = computed(() => contestNoticeVersion(props.source, props.updatedAt))

watch(
  [() => props.accountId, () => props.contestId, visible, documentVisibility, focused, version],
  ([accountId, contestId, isVisible, pageVisibility, hasFocus, current]) => {
    if (accountId && contestId && isVisible && pageVisibility === 'visible' && hasFocus && current) {
      markContestNoticeSeen(accountId, contestId, current)
    }
  },
  { immediate: true, flush: 'post' },
)

</script>

<template>
  <Card class="flex min-h-0 flex-col p-4">
    <header class="flex shrink-0 flex-wrap items-baseline justify-between gap-2 pb-2.5">
      <h2 class="flex items-center gap-2 text-[13.5px] font-semibold">
        <Megaphone class="size-4 text-muted-foreground" />
        {{ t('contests.detail.announcement') }}
      </h2>
      <span v-if="updatedAt" class="text-[11.5px] tabular-nums text-muted-foreground">
        {{ t('contests.detail.announcementUpdatedAt') }} {{ formatDateTime(updatedAt) }}
      </span>
    </header>

    <div v-if="hasContent" ref="contentElement" class="min-h-0 flex-1 overflow-auto">
      <div v-if="collapsed" class="relative max-h-[96px] overflow-hidden">
        <MarkdownView :source="source" />
        <div
          class="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-card to-transparent"
        />
      </div>
      <MarkdownView v-else :source="source" />
    </div>
    <p v-else class="flex min-h-[120px] flex-1 items-center justify-center text-center text-[13px] text-muted-foreground">
      {{ t('contests.detail.noAnnouncement') }}
    </p>

    <button
      v-if="canCollapse"
      type="button"
      class="mt-2 inline-flex shrink-0 items-center gap-1 text-[12.5px] font-medium text-brand hover:underline"
      @click="expanded = !expanded"
    >
      <ChevronDown class="size-3.5 transition-transform" :class="expanded ? 'rotate-180' : ''" />
      {{
        expanded
          ? t('contests.detail.collapseAnnouncement')
          : t('contests.detail.expandAnnouncement')
      }}
    </button>
  </Card>
</template>
