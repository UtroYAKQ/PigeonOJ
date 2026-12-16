<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { MessageSquare } from '@lucide/vue'

import { Skeleton } from '@/components/ui/skeleton'

withDefaults(defineProps<{ header?: boolean }>(), { header: true })

const { t } = useI18n()
</script>

<template>
  <div>
    <div v-if="header" class="flex items-center gap-2 border-b border-border py-3">
      <MessageSquare class="size-4 text-muted-foreground" />
      <h2 class="text-[13.5px] font-semibold">{{ t('community.comment.title') }}</h2>
      <Skeleton class="h-3.5 w-5" />
    </div>
    <div class="divide-y divide-border py-2" aria-hidden="true">
      <div v-for="n in 3" :key="n" class="flex items-start gap-2.5 py-3.5">
        <Skeleton class="size-7 shrink-0 rounded-full" />
        <div class="min-w-0 flex-1 space-y-2">
          <Skeleton class="h-3 w-24" />
          <Skeleton class="h-3.5" :class="n === 2 ? 'w-2/3' : 'w-full'" />
          <Skeleton v-if="n === 1" class="h-3.5 w-4/5" />
        </div>
      </div>
    </div>
  </div>
</template>
