<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Info, FileText } from '@lucide/vue'

import MarkdownView from '@/components/common/MarkdownView.vue'
import { Card } from '@/components/ui/card'
import ContestAnnouncement from './ContestAnnouncement.vue'
import { formatDateTime } from '@/utils/format'
import type { ContestDetail } from '@/types'

const props = defineProps<{ detail: ContestDetail; active?: boolean; accountId?: string; virtual?: boolean }>()
const { t } = useI18n()

const information = computed(() => {
  const items = [
    {
      label: t(props.virtual ? 'contests.virtual.people' : 'contests.detail.registeredCount'),
      value: String(props.detail.registered_count),
    },
    { label: t('contests.list.startTime'), value: formatDateTime(props.detail.start_time) },
    { label: t('contests.list.endTime'), value: formatDateTime(props.detail.end_time) },
    {
      label: t('contests.list.regStartTime'),
      value: formatDateTime(props.detail.register_start_time),
    },
    { label: t('contests.list.regEndTime'), value: formatDateTime(props.detail.register_end_time) },
  ]
  if (props.detail.freeze_time) {
    items.push({
      label: t('contests.list.freezeAt'),
      value: formatDateTime(props.detail.freeze_time),
    })
  }
  return items
})
</script>

<template>
  <div
    class="grid gap-3 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,360px)] lg:grid-rows-[minmax(0,1fr)] lg:items-stretch"
  >
    <Card class="flex min-h-0 flex-col p-4">
      <h2 class="flex shrink-0 items-center gap-2 text-[13.5px] font-semibold">
        <FileText class="size-4 text-muted-foreground" />
        {{ t('contests.detail.about') }}
      </h2>
      <div v-if="detail.description?.trim()" class="mt-3 lg:min-h-0 lg:flex-1 lg:overflow-auto">
        <MarkdownView :source="detail.description" />
      </div>
      <p v-else class="mt-3 flex flex-1 items-center justify-center py-6 text-center text-[13px] text-muted-foreground">
        {{ t('contests.detail.noDescription') }}
      </p>
    </Card>

    <div class="flex min-h-0 flex-col gap-3">
      <slot name="announcement">
      <ContestAnnouncement
        :source="detail.announcement"
        :updated-at="detail.announcement_updated_at"
        :contest-id="active ? detail.id : undefined"
        :account-id="accountId"
        class="lg:min-h-0 lg:flex-1"
      />

      </slot>
      <Card class="shrink-0 p-4">
        <h2 class="flex items-center gap-2 text-[13.5px] font-semibold">
          <Info class="size-4 text-muted-foreground" />
          {{ t('contests.detail.information') }}
        </h2>
        <dl class="mt-3 space-y-2.5">
          <div
            v-for="item in information"
            :key="item.label"
            class="flex items-baseline justify-between gap-3"
          >
            <dt class="shrink-0 text-[12px] text-muted-foreground">{{ item.label }}</dt>
            <dd class="text-right text-[13px] font-medium tabular-nums">{{ item.value }}</dd>
          </div>
        </dl>
      </Card>
    </div>
  </div>
</template>
