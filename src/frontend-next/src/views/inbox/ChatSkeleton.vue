<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { useI18n } from 'vue-i18n'
import { ChevronLeft, Ellipsis, ImagePlus, Loader2, Send, Smile } from '@lucide/vue'
import type { Person } from '@/api/inbox'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import BaseAvatar from '@/components/common/BaseAvatar.vue'

defineProps<{ list?: boolean; preview?: Person }>()
const emit = defineEmits<{ back: [] }>()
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
  <section v-else role="status" aria-busy="true" class="flex min-h-0 min-w-0 flex-1 flex-col">
    <span class="sr-only">{{ t('common.loading') }}</span>
    <header class="flex items-center gap-2 border-b px-3 py-2">
      <Button
        class="md:hidden"
        variant="ghost"
        size="icon"
        :aria-label="t('inbox.chat')"
        @click="emit('back')"
      >
        <ChevronLeft class="size-4" />
      </Button>
      <div v-if="preview" class="flex min-w-0 items-center gap-2">
        <BaseAvatar :src="preview.avatar_url" :name="preview.nickname" :size="32" />
        <strong class="min-w-0 text-sm"><OverflowText :text="preview.nickname || '—'" /></strong>
      </div>
      <div v-else class="flex items-center gap-2">
        <Skeleton class="size-8 shrink-0 rounded-full" />
        <Skeleton class="h-3.5 w-24" />
      </div>
      <Button
        size="icon-sm"
        variant="ghost"
        class="ml-auto size-7 text-muted-foreground"
        :aria-label="t('action.more')"
        disabled
      >
        <Ellipsis class="size-4" />
      </Button>
    </header>
    <div
      class="flex min-h-0 flex-1 flex-col items-center justify-center gap-2.5 bg-muted/20 p-4 text-sm text-muted-foreground"
    >
      <Loader2 class="size-5 animate-spin" />
      <span>{{ t('common.loading') }}</span>
    </div>
    <div class="border-t p-3">
      <div
        class="flex min-w-0 flex-1 flex-col rounded-md border border-input bg-background shadow-xs"
        aria-hidden="true"
      >
        <div class="flex min-h-16 items-start px-3 py-2">
          <span class="text-[13px] leading-6 text-muted-foreground">{{
            t('inbox.placeholder')
          }}</span>
        </div>
        <div class="flex items-center justify-between gap-2 border-t border-border/60 px-2 py-1">
          <div class="flex items-center gap-0.5">
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              class="size-7"
              disabled
              tabindex="-1"
            >
              <Smile class="size-4" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              class="size-7"
              disabled
              tabindex="-1"
            >
              <ImagePlus class="size-4" />
            </Button>
          </div>
          <Button type="button" size="sm" class="h-7 px-3" disabled tabindex="-1">
            <Send class="size-3.5" />
            {{ t('inbox.send') }}
          </Button>
        </div>
      </div>
    </div>
  </section>
</template>
