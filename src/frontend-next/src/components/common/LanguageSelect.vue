<script setup lang="ts">
import { computed } from 'vue'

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
const value = computed({
  get: () => props.modelValue,
  set: (next: ProblemLanguage) => emit('update:modelValue', next),
})
</script>

<template>
  <Select v-model="value">
    <SelectTrigger class="h-9 w-[130px] text-[13px]" :class="props.class">
      <SelectValue />
    </SelectTrigger>
    <!-- Menus stay anchored to the trigger instead of aligning the selected row. -->
    <SelectContent position="popper" align="start" side="bottom">
      <SelectItem v-for="item in options" :key="item.value" :value="item.value">
        {{ item.label }}
      </SelectItem>
    </SelectContent>
  </Select>
</template>
