<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { CalendarClock, FileText, ListChecks } from '@lucide/vue'

import { homeworkScore, type HomeworkDetail, type Progress } from '@/api/homework'
import { Card } from '@/components/ui/card'
import { formatDateTime } from '@/utils/format'

const props = defineProps<{
  task: HomeworkDetail
  mine?: Progress
}>()

const { t } = useI18n()

const total = computed(() => props.task.problems.length)
const solved = computed(() => props.mine?.solved.length ?? 0)
const percent = computed(() => (total.value ? Math.round((solved.value / total.value) * 100) : 0))
const totalScore = computed(() => (props.mine ? homeworkScore(props.mine) : 0))
</script>

<template>
  <div
    class="grid gap-3 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,360px)] lg:grid-rows-[minmax(0,1fr)] lg:items-stretch"
  >
    <Card class="flex min-h-0 flex-col p-4">
      <h2 class="flex shrink-0 items-center gap-2 text-[13.5px] font-semibold">
        <FileText class="size-4 text-muted-foreground" />
        {{ t('teams.hw.instructions') }}
      </h2>
      <div class="mt-3 lg:min-h-0 lg:flex-1 lg:overflow-auto">
        <p v-if="task.instructions" class="whitespace-pre-wrap break-words text-[13px] leading-6">
          {{ task.instructions }}
        </p>
        <p v-else class="py-10 text-center text-[13px] text-muted-foreground">
          {{ t('teams.hw.noInstructions') }}
        </p>
      </div>
    </Card>

    <div class="flex min-h-0 flex-col gap-3">
      <Card v-if="mine" class="shrink-0 p-4">
        <h2 class="flex items-center gap-2 text-[13.5px] font-semibold">
          <ListChecks class="size-4 text-muted-foreground" />
          {{ t('teams.hw.myProgress') }}
        </h2>
        <div class="mt-3 flex items-center justify-between gap-3 text-[12px] text-muted-foreground">
          <span class="tabular-nums">{{
            t('teams.hw.progressText', { done: solved, total })
          }}</span>
          <span class="tabular-nums">{{
            t('teams.hw.totalScoreValue', { score: totalScore })
          }}</span>
        </div>
        <div class="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
          <div
            class="h-full rounded-full bg-primary transition-[width] duration-300"
            :style="{ width: `${percent}%` }"
          />
        </div>
      </Card>

      <Card class="shrink-0 p-4">
        <h2 class="flex items-center gap-2 text-[13.5px] font-semibold">
          <CalendarClock class="size-4 text-muted-foreground" />
          {{ t('teams.hw.schedule') }}
        </h2>
        <dl class="mt-3 space-y-2.5">
          <div class="flex items-baseline justify-between gap-3">
            <dt class="shrink-0 text-[12px] text-muted-foreground">{{ t('teams.hw.start') }}</dt>
            <dd class="text-right text-[13px] font-medium tabular-nums">
              {{ formatDateTime(task.starts_at) }}
            </dd>
          </div>
          <div class="flex items-baseline justify-between gap-3">
            <dt class="shrink-0 text-[12px] text-muted-foreground">{{ t('teams.hw.due') }}</dt>
            <dd class="text-right text-[13px] font-medium tabular-nums">
              {{ formatDateTime(task.due_at) }}
            </dd>
          </div>
          <div class="flex items-baseline justify-between gap-3">
            <dt class="shrink-0 text-[12px] text-muted-foreground">{{ t('teams.hw.late') }}</dt>
            <dd class="text-right text-[13px] font-medium">
              {{ t(task.allow_late ? 'teams.hw.allowed' : 'teams.hw.notAllowed') }}
            </dd>
          </div>
        </dl>
      </Card>
    </div>
  </div>
</template>
