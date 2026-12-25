<script setup lang="ts">
import { useI18n } from 'vue-i18n'

defineProps<{ total: number; gradient: string }>()
const { t } = useI18n()
</script>

<template>
  <div
    data-slot="profile-stat-ring"
    class="relative size-24 shrink-0 rounded-full sm:size-28"
    :style="{ background: total > 0 ? gradient : 'var(--muted)' }"
  >
    <div class="absolute inset-[23%] grid place-content-center rounded-full bg-card text-center">
      <span class="text-base font-semibold tabular-nums">{{ total }}</span>
      <span class="text-[10px] text-muted-foreground">{{ t('userStats.total') }}</span>
    </div>
  </div>
</template>
