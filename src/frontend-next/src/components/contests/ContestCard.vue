<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Users } from '@lucide/vue'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EntityCard from '@/components/common/EntityCard.vue'

import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import { formatDateTimeRange } from '@/utils/format'
import type { ContestSummary } from '@/types'

defineProps<{ contest: ContestSummary }>()

const emit = defineEmits<{ open: [contest: ContestSummary] }>()

const { t } = useI18n()
</script>

<template>
  <EntityCard @select="emit('open', contest)">
    <div class="flex items-center gap-3">
      <BaseAvatar
        kind="contest"
        :src="contest.logo"
        :name="contest.title"
        :size="36"
        :round="false"
        :radius="8"
        bordered
        class="shrink-0"
      />
      <div class="min-w-0 flex-1">
        <div class="flex min-w-0 items-center gap-2">
          <h3
            :title="contest.title"
            class="min-w-0 flex-1 truncate text-[14px] font-semibold leading-5"
          >
            {{ contest.title }}
          </h3>
          <div class="shrink-0">
            <ContestStatusBadge :status="contest.status" />
          </div>
        </div>
        <p class="mt-1 line-clamp-1 min-h-5 text-[12.5px] leading-5 text-muted-foreground">
          {{ contest.description || t('contests.detail.noDescription') }}
        </p>
      </div>
    </div>

    <div class="mt-2.5 flex items-center gap-1.5 text-[12px] tabular-nums text-muted-foreground">
      <Users class="size-3.5 shrink-0" aria-hidden="true" />
      <span>{{ t('contests.list.registeredCount', { count: contest.registered_count }) }}</span>
    </div>

    <div
      class="mt-auto flex items-center justify-end gap-2 border-t border-border pt-2.5 text-[11px] tabular-nums text-muted-foreground"
    >

      <span class="truncate">
        {{ formatDateTimeRange(contest.start_time, contest.end_time) }}
      </span>
    </div>
  </EntityCard>
</template>