<script setup lang="ts">
/**
 * 个人主页（/user）：左热力图、右标签分布 + 语言饼图。
 * 最近提交已拆到独立 tab（/user/submissions）。
 */
import { computed, inject, ref, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import ActivityHeatmap from '@/views/user/components/ActivityHeatmap.vue'
import type { UserStats, UserTagStat } from '@/types'

const { t } = useI18n()

const stats = inject<Ref<UserStats | null>>('userStats', ref(null))

const summary = computed(() => stats.value?.summary ?? null)
const activity = computed(() => stats.value?.activity ?? [])
const tagStats = computed(() => stats.value?.tag_stats ?? [])
const languageStats = computed(() => stats.value?.language_stats ?? [])

const PIE_COLORS = ['#3b82f6', '#8b5cf6', '#f59e0b', '#10b981', '#ef4444', '#06b6d4']

const languageSegments = computed(() => {
  const total = languageStats.value.reduce((sum, item) => sum + item.count, 0)
  let acc = 0
  return languageStats.value.map((item, index) => {
    const percent = total ? (item.count / total) * 100 : 0
    const segment = {
      language: item.language,
      count: item.count,
      percent,
      color: PIE_COLORS[index % PIE_COLORS.length],
      start: acc,
      end: acc + percent,
    }
    acc += percent
    return segment
  })
})

const languageTotal = computed(() =>
  languageStats.value.reduce((sum, item) => sum + item.count, 0),
)

const languagePieStyle = computed(() => {
  if (!languageSegments.value.length) return { background: 'var(--muted)' }
  const stops = languageSegments.value
    .map((segment) => `${segment.color} ${segment.start}% ${segment.end}%`)
    .join(', ')
  return { background: `conic-gradient(${stops})` }
})

const statCards = computed(() => [
  {
    key: 'solved',
    label: t('userStats.solved'),
    value: summary.value ? String(summary.value.solved_problems) : '—',
  },
  {
    key: 'submissions',
    label: t('userStats.submissions'),
    value: summary.value ? String(summary.value.total_submissions) : '—',
  },
  {
    key: 'passRate',
    label: t('userStats.passRate'),
    value: summary.value ? `${summary.value.pass_rate}%` : '—',
  },
  {
    key: 'activeDays',
    label: t('userStats.activeDays'),
    value: summary.value ? String(summary.value.active_days) : '—',
  },
])

function tagPercent(tag: UserTagStat): number {
  if (!tag.attempted) return 0
  return Math.min(100, Math.round((tag.solved / tag.attempted) * 100))
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-4">
    <div class="grid shrink-0 grid-cols-2 gap-4 xl:grid-cols-4">
      <Card v-for="card in statCards" :key="card.key">
        <CardHeader class="gap-1 p-5">
          <CardDescription>{{ card.label }}</CardDescription>
          <CardTitle class="text-2xl tabular-nums">{{ card.value }}</CardTitle>
        </CardHeader>
      </Card>
    </div>

    <div class="grid min-h-0 flex-1 grid-cols-1 gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <Card class="flex min-h-0 flex-col">
        <CardHeader class="flex-row items-center justify-between gap-2 p-5 pb-3">
          <CardTitle class="text-sm">{{ t('userStats.activity') }}</CardTitle>
          <CardDescription>{{ t('userStats.activityHint') }}</CardDescription>
        </CardHeader>
        <CardContent class="flex flex-1 items-center px-5 pb-5">
          <ActivityHeatmap v-if="activity.length" :activity="activity" />
          <p v-else class="mx-auto py-6 text-sm text-muted-foreground">
            {{ t('userStats.noActivity') }}
          </p>
        </CardContent>
      </Card>

      <div class="grid min-h-0 grid-rows-2 gap-4">
        <Card class="flex min-h-0 flex-col">
          <CardHeader class="p-5 pb-3">
            <CardTitle class="text-sm">{{ t('userStats.tagStats') }}</CardTitle>
          </CardHeader>
          <CardContent class="min-h-0 flex-1 space-y-3 overflow-y-auto px-5 pb-5 pt-0">
            <div v-for="tag in tagStats" :key="tag.tag" class="space-y-1.5">
              <div class="flex items-center justify-between gap-2 text-[12px]">
                <span class="flex min-w-0 items-center gap-1.5">
                  <span
                    class="size-2 shrink-0 rounded-full"
                    :style="{ backgroundColor: tag.color || 'var(--primary)' }"
                  />
                  <span class="truncate">{{ tag.tag }}</span>
                </span>
                <span class="shrink-0 text-muted-foreground tabular-nums">
                  {{
                    t('userStats.solvedOfAttempted', {
                      solved: tag.solved,
                      attempted: tag.attempted,
                    })
                  }}
                </span>
              </div>
              <div class="h-1.5 overflow-hidden rounded-full bg-muted">
                <div
                  class="h-full rounded-full bg-primary"
                  :style="{ width: `${tagPercent(tag)}%` }"
                />
              </div>
            </div>
            <p v-if="!tagStats.length" class="py-6 text-center text-sm text-muted-foreground">
              {{ t('userStats.noTagStats') }}
            </p>
          </CardContent>
        </Card>

        <Card class="flex min-h-0 flex-col">
          <CardHeader class="p-5 pb-3">
            <CardTitle class="text-sm">{{ t('userStats.languageStats') }}</CardTitle>
          </CardHeader>
          <CardContent class="flex min-h-0 flex-1 items-center gap-4 px-5 pb-5 pt-0">
            <div v-if="languageSegments.length" class="relative size-28 shrink-0 rounded-full" :style="languagePieStyle">
              <div class="absolute inset-[26%] rounded-full bg-card" />
              <div class="absolute inset-0 grid place-items-center text-center">
                <div>
                  <p class="text-lg font-semibold leading-none tabular-nums">
                    {{ languageTotal }}
                  </p>
                  <p class="mt-0.5 text-[10px] text-muted-foreground">
                    {{ t('userStats.total') }}
                  </p>
                </div>
              </div>
            </div>
            <ul class="min-w-0 flex-1 space-y-2">
              <li
                v-for="segment in languageSegments"
                :key="segment.language"
                class="flex items-center justify-between gap-2 text-[12px]"
              >
                <span class="flex min-w-0 items-center gap-1.5">
                  <span
                    class="size-2 shrink-0 rounded-full"
                    :style="{ backgroundColor: segment.color }"
                  />
                  <span class="truncate">{{ segment.language }}</span>
                </span>
                <span class="shrink-0 text-muted-foreground tabular-nums">
                  {{ segment.count }} · {{ Math.round(segment.percent) }}%
                </span>
              </li>
            </ul>
            <p
              v-if="!languageSegments.length"
              class="mx-auto py-6 text-sm text-muted-foreground"
            >
              {{ t('userStats.noLanguageStats') }}
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  </div>
</template>