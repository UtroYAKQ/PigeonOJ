<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { CalendarRange, ClipboardList, ListChecks, Users } from '@lucide/vue'

import type { HomeworkDetail } from '@/api/homework'
import ToneBadge from '@/components/common/ToneBadge.vue'
import HomeworkStatusBadge from '@/components/teams/HomeworkStatusBadge.vue'
import { Card } from '@/components/ui/card'
import { formatDateTimeRange } from '@/utils/format'

defineProps<{
  task: HomeworkDetail
  now: number
}>()

const { t } = useI18n()
</script>

<template>
  <Card class="shrink-0 border-border/60 px-4 py-4 md:px-5">
    <div class="flex flex-wrap items-start gap-3 sm:gap-4">
      <span
        class="grid size-14 shrink-0 place-items-center rounded-lg border border-border bg-muted text-muted-foreground"
        aria-hidden="true"
      >
        <ClipboardList class="size-6" :stroke-width="1.8" />
      </span>

      <div class="min-w-0 flex-1 space-y-2">
        <h1
          class="min-w-0 break-words text-[18px] font-semibold leading-snug tracking-tight sm:text-[22px] sm:leading-tight"
        >
          {{ task.title }}
        </h1>

        <div class="flex flex-wrap items-center gap-1.5 sm:gap-2">
          <HomeworkStatusBadge :starts-at="task.starts_at" :due-at="task.due_at" :now="now" />
          <ToneBadge v-if="task.allow_late" tone="warning" :label="t('teams.hw.allow')" />
        </div>

        <div
          class="flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted-foreground sm:text-[12.5px]"
        >
          <span class="inline-flex items-center gap-1.5">
            <ListChecks class="size-3.5 shrink-0" />
            {{ t('teams.hw.problems') }}
            <strong class="font-semibold tabular-nums text-foreground">
              {{ task.problems.length }}
            </strong>
          </span>
          <span v-if="task.can_manage" class="inline-flex items-center gap-1.5">
            <Users class="size-3.5 shrink-0" />
            {{ t('teams.hw.member') }}
            <strong class="font-semibold tabular-nums text-foreground">
              {{ task.members.length }}
            </strong>
          </span>
          <span class="inline-flex min-w-0 items-center gap-1.5 tabular-nums">
            <CalendarRange class="size-3.5 shrink-0" />
            <span class="break-words">{{ formatDateTimeRange(task.starts_at, task.due_at) }}</span>
          </span>
        </div>
      </div>

      <div class="flex w-full shrink-0 items-center justify-end gap-2 sm:w-auto">
        <slot />
      </div>
    </div>
  </Card>
</template>
