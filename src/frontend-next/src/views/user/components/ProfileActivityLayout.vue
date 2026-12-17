<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import type { UserActivityDay, UserPublicSummary } from '@/types'
import ActivityHeatmap from './ActivityHeatmap.vue'

const props = defineProps<{
  summary: UserPublicSummary | null
  activity: UserActivityDay[]
  showEmptyHeatmap?: boolean
}>()
const { t } = useI18n()

const statCards = computed(() => [
  {
    key: 'solved',
    label: t('userStats.solved'),
    value: props.summary ? String(props.summary.solved_problems) : '—',
  },
  {
    key: 'submissions',
    label: t('userStats.submissions'),
    value: props.summary ? String(props.summary.total_submissions) : '—',
  },
  {
    key: 'passRate',
    label: t('userStats.passRate'),
    value: props.summary ? `${props.summary.pass_rate}%` : '—',
  },
  {
    key: 'activeDays',
    label: t('userStats.activeDays'),
    value: props.summary ? String(props.summary.active_days) : '—',
  },
])
</script>

<template>
  <div class="flex flex-col gap-4 xl:min-h-0 xl:flex-1">
    <div class="grid shrink-0 grid-cols-2 gap-4 xl:grid-cols-4">
      <Card v-for="card in statCards" :key="card.key">
        <CardHeader class="gap-1 p-5">
          <CardDescription>{{ card.label }}</CardDescription>
          <CardTitle class="text-2xl tabular-nums">{{ card.value }}</CardTitle>
        </CardHeader>
      </Card>
    </div>

    <div class="grid grid-cols-1 gap-4 xl:min-h-0 xl:flex-1 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card class="flex min-h-0 flex-col">
        <CardHeader class="flex-row items-center justify-between gap-2 p-5 pb-3">
          <CardTitle class="text-sm">{{ t('userStats.activity') }}</CardTitle>
          <CardDescription>{{ t('userStats.activityHint') }}</CardDescription>
        </CardHeader>
        <CardContent class="flex flex-1 items-center px-5 pb-5">
          <ActivityHeatmap v-if="activity.length || showEmptyHeatmap" :activity="activity" />
          <p v-else class="mx-auto py-6 text-sm text-muted-foreground">
            {{ t('userStats.noActivity') }}
          </p>
        </CardContent>
      </Card>

      <div class="grid gap-4 xl:min-h-0 xl:grid-rows-2">
        <slot />
      </div>
    </div>
  </div>
</template>
