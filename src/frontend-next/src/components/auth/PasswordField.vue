<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { ref } from 'vue'
import { Eye, EyeOff } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { cn } from 'cn'

import { Input } from '@/components/ui/input'

const props = defineProps<{
  modelValue: string
  class?: HTMLAttributes['class']
  autocomplete?: string
  disabled?: boolean
  ariaLabel?: string
}>()
const emit = defineEmits<{
  'update:modelValue': [value: string]
  blur: [event: FocusEvent]
  keydown: [event: KeyboardEvent]
}>()

const { t } = useI18n()
const visible = ref(false)

function onInput(event: Event): void {
  emit('update:modelValue', (event.target as HTMLInputElement).value)
}
</script>

<template>
  <div class="relative">
    <Input
      :model-value="props.modelValue"
      :type="visible ? 'text' : 'password'"
      :autocomplete="props.autocomplete"
      :disabled="props.disabled"
      :aria-label="props.ariaLabel"
      :class="cn('h-10 pr-10 text-[13.5px]', props.class)"
      @input="onInput"
      @blur="emit('blur', $event)"
      @keydown="emit('keydown', $event)"
    />
    <button
      type="button"
      class="absolute inset-y-0 right-0 grid w-10 place-items-center text-muted-foreground transition-colors hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
      :disabled="props.disabled"
      :aria-label="visible ? t('app.hidePassword') : t('app.showPassword')"
      @click="visible = !visible"
    >
      <EyeOff v-if="visible" class="size-4" />
      <Eye v-else class="size-4" />
    </button>
  </div>
</template>

<style scoped>
input::-ms-reveal {
  display: none;
}
</style>
