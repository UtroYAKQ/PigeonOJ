<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { choices, languageOptions } from '@/constants/languages'
import type { LanguageScope, ProblemLanguage } from '@/types'

const props = defineProps<{ modelValue: ProblemLanguage; scope?: LanguageScope; class?: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: ProblemLanguage] }>()

const options = computed(() => languageOptions.filter(({ value }) => choices(props.scope).includes(value)))
// Reka restores focus to the trigger after selecting an item. On Chromium this
// can also match :focus-visible after a pointer selection. Retain the focus
// position (including subsequent Tab navigation), but not the false keyboard ring.
const pointerSelected = ref(false)

function onSelect(event: CustomEvent<{ originalEvent: Event }>): void {
  pointerSelected.value = event.detail.originalEvent.type === 'pointerup'
}

const value = computed({
  get: () => props.modelValue,
  set: (next: ProblemLanguage) => emit('update:modelValue', next),
})
</script>

<template>
  <Select v-model="value">
    <SelectTrigger
      class="h-9 w-[130px] text-[13px]"
      :class="[props.class, pointerSelected && 'focus-visible:border-input focus-visible:ring-0']"
      @blur="pointerSelected = false"
      @keydown="pointerSelected = false"
    >
      <SelectValue />
    </SelectTrigger>
    <!-- Menus stay anchored to the trigger instead of aligning the selected row. -->
    <SelectContent position="popper" align="start" side="bottom">
      <SelectItem v-for="item in options" :key="item.value" :value="item.value" @select="onSelect">
        {{ item.label }}
      </SelectItem>
    </SelectContent>
  </Select>
</template>
