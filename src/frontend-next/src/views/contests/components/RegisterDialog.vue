<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useI18n } from 'vue-i18n'
import { Loader2 } from '@lucide/vue'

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
import type { ContestDetail } from '@/types'

const props = defineProps<{
  open: boolean
  detail: ContestDetail
  registering?: boolean
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  confirm: [value?: string]
}>()

const { t } = useI18n()

const value = ref('')
const enabled = computed(() => props.detail.identifier_prompt != null)
const editing = computed(() => props.detail.my_registration === 'registered' && enabled.value)
watch(() => [props.open, props.detail.id] as const, () => {
  value.value = props.detail.my_participant_identifier ?? ''
}, { immediate: true })
function confirm(): void {
  if (props.registering || (enabled.value && !value.value.trim())) return
  emit('confirm', enabled.value ? value.value.trim() : undefined)
}

function onOpenChange(value: boolean): void {
  if (props.registering) return
  emit('update:open', value)
}
</script>

<template>
  <Dialog :open="open" @update:open="onOpenChange">
    <DialogContent class="sm:max-w-md">
      <DialogHeader>
        <DialogTitle>{{ t(editing ? 'contests.identifier.edit' : 'contests.detail.register') }}</DialogTitle>
        <DialogDescription>{{ detail.title }}</DialogDescription>
      </DialogHeader>

      <dl v-if="!editing" class="grid grid-cols-2 gap-x-4 gap-y-3 text-[13px]">
        <div class="space-y-0.5">
          <dt class="text-[12px] text-muted-foreground">{{ t('contests.list.ruleType') }}</dt>
          <dd class="font-medium">{{ detail.rule_type }}</dd>
        </div>
        <div class="space-y-0.5">
          <dt class="text-[12px] text-muted-foreground">{{ t('contests.list.startTime') }}</dt>
          <dd class="font-medium tabular-nums">{{ formatDateTime(detail.start_time) }}</dd>
        </div>
        <div class="space-y-0.5">
          <dt class="text-[12px] text-muted-foreground">{{ t('contests.list.endTime') }}</dt>
          <dd class="font-medium tabular-nums">{{ formatDateTime(detail.end_time) }}</dd>
        </div>
        <div class="space-y-0.5">
          <dt class="text-[12px] text-muted-foreground">{{ t('contests.list.regStartTime') }}</dt>
          <dd class="font-medium tabular-nums">{{ formatDateTime(detail.register_start_time) }}</dd>
        </div>
        <div class="space-y-0.5">
          <dt class="text-[12px] text-muted-foreground">{{ t('contests.list.regEndTime') }}</dt>
          <dd class="font-medium tabular-nums">{{ formatDateTime(detail.register_end_time) }}</dd>
        </div>
      </dl>

      <div v-if="enabled" class="grid min-w-0 gap-2">
        <Label for="contest-registration-identifier">{{ t('contests.identifier.label') }}</Label>
        <p v-if="detail.identifier_prompt" id="identifier-instructions" class="break-words text-sm">{{ detail.identifier_prompt }}</p>
        <Input id="contest-registration-identifier" v-model="value" required :maxlength="64" :disabled="registering"
          :aria-describedby="detail.identifier_prompt ? 'identifier-instructions identifier-notice' : 'identifier-notice'"
          @keydown.enter.prevent="confirm" />
        <p id="identifier-notice" class="text-xs text-muted-foreground">{{ t('contests.identifier.notice') }}</p>
      </div>

      <DialogFooter>
        <Button variant="outline" :disabled="registering" @click="onOpenChange(false)">
          {{ t('action.cancel') }}
        </Button>
        <Button :disabled="registering || (enabled && !value.trim())" @click="confirm">
          <Loader2 v-if="registering" class="size-4 animate-spin" />
          {{ t(editing ? 'action.save' : 'contests.detail.register') }}
        </Button>
      </DialogFooter>
    </DialogContent>
  </Dialog>
</template>
