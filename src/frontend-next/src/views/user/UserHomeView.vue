<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
/**
 * 个人主页（/user）：左热力图、右标签分布 + 语言饼图。
 * 最近提交已拆到独立 tab（/user/submissions）。
 */
import { computed, inject, ref, type Ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import ProfileActivityLayout from './components/ProfileActivityLayout.vue'
import ProfileStatRing from './components/ProfileStatRing.vue'
import type { UserStats } from '@/types'

const { t } = useI18n()

const stats = inject<Ref<UserStats | null>>('userStats', ref(null))
const loading = inject<Ref<boolean>>('userStatsLoading', ref(false))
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

const tagGradient = computed(() => {
  if (!tagTotal.value) return ''
  const stops = tagSegments.value
    .map((segment) => `${segment.color} ${segment.start}% ${segment.end}%`)
    .join(', ')
  return `conic-gradient(${stops})`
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

const languageGradient = computed(() => {
  if (!languageTotal.value) return ''
  const stops = languageSegments.value
    .map((segment) => `${segment.color} ${segment.start}% ${segment.end}%`)
    .join(', ')
  return `conic-gradient(${stops})`
})

</script>

<template>
  <div v-if="loading && !stats" class="grid flex-1 place-items-center py-16">
    <Loader2 class="size-5 animate-spin text-muted-foreground" />
  </div>
  <ProfileActivityLayout v-else-if="stats" :summary="stats.summary" :activity="stats.activity">
    <Card class="flex min-h-0 flex-col">
      <CardHeader class="p-5 pb-3">
        <CardTitle class="text-sm">{{ t('userStats.tagStats') }}</CardTitle>
      </CardHeader>
      <CardContent class="flex min-h-0 flex-1 items-center gap-4 px-5 pb-5 pt-0">
        <ProfileStatRing :total="tagTotal" :gradient="tagGradient" />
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
        <ProfileStatRing :total="languageTotal" :gradient="languageGradient" />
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
  <p v-else class="py-6 text-center text-sm text-muted-foreground">{{ t('common.loadFailed') }}</p>
</template>
