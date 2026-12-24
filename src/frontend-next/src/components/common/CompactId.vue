<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { TooltipHint } from '@/components/ui/tooltip'
import { copyToClipboard } from '@/utils/clipboard'
import { message } from '@/utils/feedback'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  value?: string | null
  prefix?: string
  placeholder?: string
}>(), { value: null, prefix: '', placeholder: '—' })

const { t } = useI18n()
const generatedId = /^(?:[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}|[\da-f]{16}|[\da-f]{32})$/i
const displayValue = computed(() => props.value && generatedId.test(props.value)
  ? props.value.slice(0, 8) : props.value)

async function copy(): Promise<void> {
  if (!props.value) return
  if (await copyToClipboard(props.value)) message.success(t('common.copied'))
  else message.error(t('common.copyFailed'))
}
</script>

<template>
  <TooltipHint v-if="value" :text="value">
    <button
      v-bind="$attrs"
      type="button"
      class="max-w-full cursor-pointer rounded-sm bg-transparent text-left font-mono text-xs [overflow-wrap:anywhere] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      :aria-label="`${t('action.copy')}: ${value}`"
      @click.stop="copy"
      @keydown.stop
    >{{ prefix }}{{ displayValue }}</button>
  </TooltipHint>
  <span v-else v-bind="$attrs">{{ placeholder }}</span>
</template>
