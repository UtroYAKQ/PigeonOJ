<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Skeleton } from '@/components/ui/skeleton'

defineProps<{ list?: boolean }>()
const { t } = useI18n()
</script>

<template>
  <div v-if="list" role="status" class="overflow-hidden">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <div
      v-for="width in ['w-3/4', 'w-1/2', 'w-4/5', 'w-2/3', 'w-3/5']"
      :key="width"
      class="flex items-center gap-3 px-4 py-4"
    >
      <Skeleton class="size-9 shrink-0 rounded-full" />
      <div class="min-w-0 flex-1 space-y-2">
        <Skeleton class="h-3.5 w-20" />
        <Skeleton class="h-3" :class="width" />
      </div>
    </div>
  </div>
  <div v-else role="status" class="flex min-h-0 min-w-0 flex-1 flex-col">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <div class="flex items-center gap-2 border-b px-3 py-2">
      <Skeleton class="size-8 rounded-full" />
      <Skeleton class="h-3.5 w-24" />
    </div>
    <div class="min-h-0 flex-1 space-y-6 overflow-hidden bg-muted/20 p-4">
      <Skeleton class="h-10 w-2/5 max-w-60 rounded-2xl rounded-tl-sm" />
      <Skeleton class="ml-auto h-10 w-1/4 max-w-36 rounded-2xl rounded-tr-sm" />
      <Skeleton class="h-16 w-3/5 max-w-80 rounded-2xl rounded-tl-sm" />
      <Skeleton class="ml-auto h-10 w-1/3 max-w-48 rounded-2xl rounded-tr-sm" />
    </div>
    <div class="border-t p-3">
      <Skeleton class="h-[104px] w-full rounded-md" />
    </div>
  </div>
</template>
