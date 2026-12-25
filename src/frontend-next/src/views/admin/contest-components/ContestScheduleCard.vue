<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Info, Loader2 } from '@lucide/vue'
import { useId } from 'vue'

import { Button } from '@/components/ui/button'
import { TooltipHint } from '@/components/ui/tooltip'
import DateTimeField from '@/components/common/DateTimeField.vue'
import ContestToolCard from './ContestToolCard.vue'

defineProps<{
  busy?: boolean
  freeze: number | null
  /** 正在延迟开赛的分钟数（null = 空闲），用于按钮 loading */
  delayingMinutes: number | null
  /** 正在延时的分钟数（null = 空闲），用于按钮 loading */
  extendingMinutes: number | null
  freezeSaving: boolean
  canDelay: boolean
  canExtend: boolean
  canAdjustFreeze: boolean
}>()

defineEmits<{
  'update:freeze': [value: number | null]
  delayStart: [minutes: number]
  extend: [minutes: number]
  saveFreeze: []
}>()

const { t } = useI18n()
const freezeInputId = useId()

const delayOptions = [
  { minutes: 15, label: 'contests.tools.delayBy15' },
  { minutes: 30, label: 'contests.tools.delayBy30' },
  { minutes: 60, label: 'contests.tools.delayBy60' },
] as const

const extendOptions = [
  { minutes: 15, label: 'contests.tools.extendBy15' },
  { minutes: 30, label: 'contests.tools.extendBy30' },
  { minutes: 60, label: 'contests.tools.extendBy60' },
] as const

</script>

<template>
  <ContestToolCard :title="t('contests.tools.schedule')">
    <div v-if="canDelay || canExtend" class="space-y-1.5">
      <p class="text-[12px] font-medium">{{ t(canDelay ? 'contests.tools.delayStart' : 'contests.tools.extend') }}</p>
      <div class="flex flex-wrap gap-1.5">
        <Button
          v-for="option in (canDelay ? delayOptions : extendOptions)"
          :key="option.minutes"
          variant="outline"
          size="sm"
          :disabled="busy || delayingMinutes !== null || extendingMinutes !== null"
          @click="canDelay ? $emit('delayStart', option.minutes) : $emit('extend', option.minutes)"
        >
          <Loader2
            v-if="delayingMinutes === option.minutes || extendingMinutes === option.minutes"
            class="size-3.5 animate-spin"
          />
          {{ t(option.label) }}
        </Button>
      </div>
    </div>

    <div v-if="canAdjustFreeze" class="space-y-1.5" :class="{ 'border-t border-border pt-2': canDelay || canExtend }">
      <div class="flex items-center gap-1">
        <label :for="freezeInputId" class="text-[12px] font-medium">{{ t('contests.tools.freezeAt') }}</label>
        <TooltipHint :text="t('contests.tools.freezeHint')">
          <button
            type="button"
            class="rounded-sm p-0.5 text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring"
            :aria-label="t('contests.tools.freezeHint')"
          >
            <Info class="size-3.5" />
          </button>
        </TooltipHint>
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <DateTimeField
          :id="freezeInputId"
          :model-value="freeze"
          :disabled="busy"
          class="min-w-0 flex-1"
          @update:model-value="$emit('update:freeze', $event)"
        />
        <Button
          variant="outline"
          size="sm"
          :aria-label="t('contests.tools.freezeSave')"
          :disabled="busy || freezeSaving"
          @click="$emit('saveFreeze')"
        >
          <Loader2 v-if="freezeSaving" class="size-3.5 animate-spin" />
          {{ t('action.save') }}
        </Button>
      </div>
    </div>
  </ContestToolCard>
</template>
