<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ assigned: number; submitted: number; completed: number }>()
const { t } = useI18n()

const percent = computed(() => props.assigned > 0
  ? Math.min(100, Math.max(0, (props.completed / props.assigned) * 100))
  : 0)
</script>

<template>
  <div class="min-w-0 space-y-1.5">
    <div class="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5 text-xs tabular-nums">
      <span class="font-medium">{{ t('adminHomework.progressCount', { done: completed, total: assigned }) }}</span>
      <span class="text-muted-foreground">{{ t('adminHomework.submittedShort', { count: submitted }) }}</span>
    </div>
    <div class="h-1.5 w-full overflow-hidden rounded-full bg-muted" aria-hidden="true">
      <div class="h-full rounded-full bg-primary" :style="{ width: `${percent}%` }" />
    </div>
  </div>
</template>
