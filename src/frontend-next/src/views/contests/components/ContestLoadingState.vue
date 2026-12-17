<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import { Card } from '@/components/ui/card'

const { t } = useI18n()
</script>

<template>
  <Card class="grid flex-1 place-items-center" role="status">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <div class="w-full max-w-xl space-y-4 p-8" aria-hidden="true">
      <div class="flex items-center gap-4">
        <div class="size-16 animate-pulse rounded-lg bg-muted" />
        <div class="flex-1 space-y-2">
          <div class="h-4 w-1/3 animate-pulse rounded bg-muted" />
          <div class="h-3 w-2/3 animate-pulse rounded bg-muted" />
          <div class="h-3 w-1/2 animate-pulse rounded bg-muted" />
        </div>
      </div>
    </div>
  </Card>
</template>
