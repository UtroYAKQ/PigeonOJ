<script
  setup
  lang="ts"
  generic="T extends Pick<ContestSummary, 'title' | 'status' | 'start_time' | 'end_time' | 'logo'> & Partial<Pick<ContestSummary, 'registered_count'>>"
>
import { useI18n } from 'vue-i18n'
import OverflowText from '@/components/common/OverflowText.vue'
import { Users } from '@lucide/vue'

import BaseAvatar from '@/components/common/BaseAvatar.vue'
import EntityCard from '@/components/common/EntityCard.vue'

import ContestStatusBadge from '@/components/contests/ContestStatusBadge.vue'
import { formatDateTimeRange } from '@/utils/format'
import type { ContestSummary } from '@/types'

defineProps<{ contest: T }>()

const emit = defineEmits<{ open: [contest: T] }>()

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
        <h3 class="text-[14px] font-semibold leading-5"><OverflowText :text="contest.title" :focusable="false" /></h3>
        <div class="mt-1 flex min-h-5 items-center">
          <ContestStatusBadge :status="contest.status" plain />
        </div>
      </div>
    </div>

    <div class="mt-2.5 flex min-h-5 items-center gap-1.5 text-[12px] tabular-nums text-muted-foreground">
      <template v-if="contest.registered_count != null">
        <Users class="size-3.5 shrink-0" aria-hidden="true" />
        <span>{{ t('contests.list.registeredCount', { count: contest.registered_count }) }}</span>
      </template>
    </div>

    <div
      class="mt-auto flex items-center justify-end gap-2 border-t border-border pt-2.5 text-[11px] tabular-nums text-muted-foreground"
    >
      <OverflowText class="truncate" :text="formatDateTimeRange(contest.start_time, contest.end_time)" :focusable="false" />
    </div>
  </EntityCard>
</template>