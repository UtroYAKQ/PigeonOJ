<script setup lang="ts">
import { onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { Mail } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { counts, poll, resetCounts, refreshCounts } from './poll'
const route = useRoute()
const { t } = useI18n()
poll(refreshCounts, 30000)
onUnmounted(resetCounts)
</script>
<template>
  <RouterLink
    to="/inbox"
    :aria-label="t('inbox.title') + ' ' + (counts?.total ?? 0)"
    class="relative flex size-9 items-center justify-center rounded-md hover:bg-muted"
    :class="{ 'text-primary': route.meta.context === '/inbox' }"
  >
    <Mail class="size-5" />
    <span
      v-if="counts?.total"
      class="absolute -right-1 -top-0.5 min-w-4 rounded-full bg-destructive px-1 text-center text-[10px] font-semibold leading-4 text-white"
      >{{ counts.total > 99 ? '99+' : counts.total }}</span
    >
  </RouterLink>
</template>
