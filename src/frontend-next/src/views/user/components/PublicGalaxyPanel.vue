<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

import { getUserPublicActivity } from '@/api/users'
import ActivityHeatmap from './ActivityHeatmap.vue'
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
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(() => props.userId, load)
</script>

<template>
  <div class="rounded-xl border bg-card p-4 sm:p-5">
    <h2 class="mb-4 text-sm font-semibold">{{ t('userProfile.galaxy') }}</h2>
    <div v-if="loading" class="flex justify-center py-16">
      <Loader2 class="size-5 animate-spin text-muted-foreground" />
    </div>
    <ActivityHeatmap v-else :activity="data?.activity ?? []" />
  </div>
</template>