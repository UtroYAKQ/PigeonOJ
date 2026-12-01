<script setup lang="ts">
import { useI18n } from 'vue-i18n'

import MarkdownView from '@/components/common/MarkdownView.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { formatDateTime } from '@/utils/format'

defineProps<{ content: string; updatedAt?: string | null }>()

const open = defineModel<boolean>('open', { default: false })
const { t } = useI18n()
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="max-h-[80vh] overflow-hidden sm:max-w-[640px]">
      <DialogHeader>
        <DialogTitle class="text-[15px]">{{ t('contests.notice.title') }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('contests.notice.title') }}</DialogDescription>
      </DialogHeader>

      <p v-if="updatedAt" class="text-[11.5px] tabular-nums text-muted-foreground">
        {{ t('contests.detail.announcementUpdatedAt') }} {{ formatDateTime(updatedAt) }}
      </p>

      <div class="max-h-[56vh] overflow-auto pr-1">
        <MarkdownView :source="content" />
      </div>

      <DialogFooter>
        <Button class="h-9" @click="open = false">{{ t('contests.notice.close') }}</Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>