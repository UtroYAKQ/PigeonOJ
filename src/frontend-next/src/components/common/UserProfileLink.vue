<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'

const route = useRoute()

defineProps<{
  userId?: string | null
  nickname?: string | null
}>()
</script>

<template>
  <RouterLink
    v-if="userId && nickname"
    :to="{
      name: route.path.startsWith('/admin/') ? 'admin-user-profile' : 'user-public-profile',
      params: { id: userId },
    }"
    :aria-label="nickname"
    class="inline-flex min-w-0 max-w-full items-center gap-2 rounded-sm align-middle transition-colors hover:text-primary hover:underline focus-visible:ring-2 focus-visible:ring-ring"
    @click.stop
    @keydown.enter.stop
    @keydown.space.stop
  >
    <slot><span class="truncate">{{ nickname }}</span></slot>
  </RouterLink>
  <span v-else class="inline-flex min-w-0 max-w-full items-center gap-2 align-middle">
    <slot>{{ nickname || '—' }}</slot>
  </span>
</template>
