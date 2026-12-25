<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { Loader2, Pencil, X } from '@lucide/vue'

import PageActionLabel from '@/components/common/PageActionLabel.vue'
import MarkdownEditor from '@/components/common/MarkdownEditor.vue'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { formatDateTime } from '@/utils/format'
import type { ContestStatusType } from '@/types'
import ContestToolCard from './ContestToolCard.vue'

const props = defineProps<{
  modelValue: string
  busy?: boolean
  published?: string | null
  status: ContestStatusType
  saving?: boolean
  dirty?: boolean
  updatedAt?: string | null
}>()

defineEmits<{
  'update:modelValue': [value: string]
  save: []
}>()

const { t } = useI18n()
const open = ref(false)
const wide = useMediaQuery('(min-width: 1024px)')
watch(wide, (desktop) => { if (desktop) open.value = false })
const hint = computed(() =>
  props.status === 'scheduled'
    ? t('contests.tools.announcementPrepare')
    : t('contests.tools.announcementHint'),
)
</script>

<template>
  <ContestToolCard
    v-if="wide"
    :title="t('contests.tools.announcement')"
    :hint="hint"
    class="h-full min-h-0"
  >
    <template #actions>
      <Button class="ml-auto" :disabled="!dirty || busy || saving" :aria-busy="saving" @click="$emit('save')">
        <PageActionLabel :loading="saving">{{ t('action.save') }}</PageActionLabel>
      </Button>
    </template>
    <MarkdownEditor
      :model-value="modelValue"
      :aria-label="t('contests.tools.editAnnouncement')"
      :placeholder="t('contests.tools.announcementPlaceholder')"
      compact
      fill
      @update:model-value="$emit('update:modelValue', $event)"
    />
    <span v-if="updatedAt" class="shrink-0 text-[12px] text-muted-foreground">
      {{ t('contests.detail.announcementUpdatedAt') }} {{ formatDateTime(updatedAt) }}
    </span>
  </ContestToolCard>

  <ContestToolCard v-else :title="t('contests.tools.announcement')">
    <p class="line-clamp-2 whitespace-pre-line text-[13px] leading-5 text-muted-foreground [overflow-wrap:anywhere]">
      {{ published?.trim() || t('contests.detail.noAnnouncement') }}
    </p>

    <Dialog v-model:open="open">
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <DialogTrigger as-child>
          <Button variant="outline" size="sm" :disabled="busy">
            <Pencil class="size-3.5" />
            {{ t('contests.tools.editAnnouncement') }}
          </Button>
        </DialogTrigger>
        <span v-if="updatedAt" class="text-[12px] text-muted-foreground">
          {{ t('contests.detail.announcementUpdatedAt') }} {{ formatDateTime(updatedAt) }}
        </span>
      </div>
      <DialogContent
        :show-close-button="false"
        class="inset-0 flex h-dvh max-w-none translate-x-0 translate-y-0 flex-col gap-3 rounded-none p-4 sm:max-w-none"
      >
        <DialogHeader class="shrink-0 pr-10 text-left">
          <DialogTitle>{{ t('contests.tools.announcement') }}</DialogTitle>
          <DialogDescription>{{ hint }}</DialogDescription>
          <DialogClose as-child>
            <Button
              variant="ghost"
              size="icon-sm"
              class="absolute top-3 right-3"
              :aria-label="t('action.close')"
            >
              <X class="size-4" />
            </Button>
          </DialogClose>
        </DialogHeader>
        <MarkdownEditor
          :model-value="modelValue"
          compact
          fill
          :aria-label="t('contests.tools.editAnnouncement')"
          :placeholder="t('contests.tools.announcementPlaceholder')"
          @update:model-value="$emit('update:modelValue', $event)"
        />
        <DialogFooter class="shrink-0">
          <Button size="sm" :disabled="!dirty || busy || saving" @click="$emit('save')">
            <Loader2 v-if="saving" class="size-3.5 animate-spin" />
            {{ t('action.save') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </ContestToolCard>
</template>
