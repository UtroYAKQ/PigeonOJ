<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { getUserPublicActivity } from '@/api/users'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import ProfileActivityLayout from './ProfileActivityLayout.vue'
import type { UserPublicActivity } from '@/types'

const props = defineProps<{ userId: string }>()

const { t } = useI18n()

const data = ref<UserPublicActivity | null>(null)
const loading = ref(false)

async function load(): Promise<void> {
  if (!props.userId) return
  loading.value = true
  try {
    data.value = await getUserPublicActivity(props.userId)
  } catch {
    data.value = null
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.userId, load)

const charts = computed(() => {
  if (!data.value) return []
  const { summary, activity } = data.value
  return [
    {
      title: t('userProfile.submissionBreakdown'),
      total: summary.total_submissions,
      count: summary.accepted_submissions,
      labels: [t('userProfile.accepted'), t('userProfile.otherSubmissions')],
      color: '#10b981',
    },
    {
      title: t('userProfile.activeBreakdown'),
      total: summary.active_days,
      count: activity.filter((day) => day.accepted > 0).length,
      labels: [t('userProfile.acceptedDays'), t('userProfile.practiceDays')],
      color: '#3b82f6',
    },
  ]
})
</script>

<template>
  <div v-if="loading" class="grid flex-1 place-items-center py-16">
    <Loader2 class="size-5 animate-spin text-muted-foreground" />
  </div>
  <ProfileActivityLayout
    v-else-if="data"
    :summary="data.summary"
    :activity="data.activity"
    show-empty-heatmap
  >
    <Card v-for="chart in charts" :key="chart.title" class="flex min-h-0 flex-col">
      <CardHeader class="p-5 pb-3">
        <CardTitle class="text-sm">{{ chart.title }}</CardTitle>
      </CardHeader>
      <CardContent class="flex min-h-0 flex-1 items-center gap-4 px-5 pb-5 pt-0">
        <div
          class="relative size-24 shrink-0 rounded-full sm:size-28"
          :style="{
            background: chart.total
              ? `conic-gradient(${chart.color} ${chart.count / chart.total * 100}%, var(--muted) 0)`
              : 'var(--muted)',
          }"
        >
          <div class="absolute inset-[23%] grid place-content-center rounded-full bg-card text-center">
            <span class="text-base font-semibold tabular-nums">{{ chart.total }}</span>
            <span class="text-[10px] text-muted-foreground">{{ t('userStats.total') }}</span>
          </div>
        </div>
        <ul class="min-w-0 flex-1 space-y-2">
          <li
            v-for="(label, index) in chart.labels"
            :key="label"
            class="flex items-center justify-between gap-2 text-xs"
          >
            <span class="flex items-center gap-1.5">
              <span
                class="size-2 shrink-0 rounded-full"
                :style="{ backgroundColor: index === 0 ? chart.color : 'var(--border)' }"
              />
              {{ label }}
            </span>
            <span class="tabular-nums text-muted-foreground">
              {{ index === 0 ? chart.count : chart.total - chart.count }}
            </span>
          </li>
        </ul>
      </CardContent>
    </Card>
  </ProfileActivityLayout>
  <p v-else class="py-6 text-center text-sm text-muted-foreground">{{ t('common.loadFailed') }}</p>
</template>
