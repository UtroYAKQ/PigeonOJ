<script setup lang="ts">
import { Loader2 } from '@lucide/vue'

defineProps<{ loading?: boolean }>()
</script>

<template>
  <span class="relative inline-flex items-center justify-center">
    <span class="inline-flex items-center justify-center gap-1.5" :class="{ 'opacity-0': loading }">
      <slot />
    </span>
    <Loader2
      v-if="loading"
      class="absolute left-1/2 top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 animate-spin"
      aria-hidden="true"
    />
  </span>
</template>
