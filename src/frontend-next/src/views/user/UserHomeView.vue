<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
/**
 * 个人主页（/user）：左热力图、右标签分布 + 语言饼图。
 * 最近提交已拆到独立 tab（/user/submissions）。
 */
import { computed, inject, ref, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import ProfileActivityLayout from './components/ProfileActivityLayout.vue'
import type { UserStats } from '@/types'

const { t } = useI18n()

const stats = inject<Ref<UserStats | null>>('userStats', ref(null))

const summary = computed(() => stats.value?.summary ?? null)
const activity = computed(() => stats.value?.activity ?? [])
const tagStats = computed(() => (stats.value?.tag_stats ?? []).slice(0, 5))
const languageStats = computed(() => stats.value?.language_stats ?? [])

const PIE_COLORS = ['#3b82f6', '#8b5cf6', '#f59e0b', '#10b981', '#ef4444', '#06b6d4']

const tagTotal = computed(() => tagStats.value.reduce((sum, item) => sum + item.attempted, 0))

const tagSegments = computed(() => {
  const total = tagTotal.value
  let acc = 0
  return tagStats.value.map((item, index) => {
    const percent = total ? (item.attempted / total) * 100 : 0
    const segment = {
      tag: item.tag,
      attempted: item.attempted,
      solved: item.solved,
      percent,
      color: item.color || PIE_COLORS[index % PIE_COLORS.length],
      start: acc,
      end: acc + percent,
    }
    acc += percent
    return segment
  })
})

const tagPieStyle = computed(() => {
  if (!tagSegments.value.length) return { background: 'var(--muted)' }
  const stops = tagSegments.value
    .map((segment) => `${segment.color} ${segment.start}% ${segment.end}%`)
    .join(', ')
  return { background: `conic-gradient(${stops})` }
})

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

</script>

<template>
  <ProfileActivityLayout :summary="summary" :activity="activity">
    <Card class="flex min-h-0 flex-col">
      <CardHeader class="p-5 pb-3">
        <CardTitle class="text-sm">{{ t('userStats.tagStats') }}</CardTitle>
      </CardHeader>
      <CardContent class="flex min-h-0 flex-1 items-center gap-4 px-5 pb-5 pt-0">
        <div
          v-if="tagSegments.length"
          class="relative size-28 shrink-0 rounded-full"
          :style="tagPieStyle"
        >
          <div class="absolute inset-[26%] rounded-full bg-card" />
          <div class="absolute inset-0 grid place-items-center text-center">
            <div>
              <p class="text-lg font-semibold leading-none tabular-nums">
                {{ tagTotal }}
              </p>
              <p class="mt-0.5 text-[10px] text-muted-foreground">
                {{ t('userStats.total') }}
              </p>
            </div>
          </div>
        </div>
        <ul v-if="tagSegments.length" class="min-w-0 flex-1 space-y-2">
          <li
            v-for="segment in tagSegments"
            :key="segment.tag"
            class="flex items-center justify-between gap-2 text-[12px]"
          >
            <span class="flex min-w-0 items-center gap-1.5">
              <span
                class="size-2 shrink-0 rounded-full"
                :style="{ backgroundColor: segment.color }"
              />
              <OverflowText class="truncate" :text="segment.tag" />
            </span>
            <span class="shrink-0 text-muted-foreground tabular-nums">
              {{ Math.round(segment.percent) }}%
            </span>
          </li>
        </ul>
        <p
          v-if="!tagSegments.length"
          class="flex-1 py-6 text-center text-sm text-muted-foreground"
        >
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
        <ul v-if="languageSegments.length" class="min-w-0 flex-1 space-y-2">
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
              <OverflowText class="truncate" :text="segment.language" />
            </span>
            <span class="shrink-0 text-muted-foreground tabular-nums">
              {{ segment.count }} · {{ Math.round(segment.percent) }}%
            </span>
          </li>
        </ul>
        <p
          v-if="!languageSegments.length"
          class="flex-1 py-6 text-center text-sm text-muted-foreground"
        >
          {{ t('userStats.noLanguageStats') }}
        </p>
      </CardContent>
    </Card>
  </ProfileActivityLayout>
</template>
