<script setup lang="ts">
import type { TooltipContentProps } from 'reka-ui'
import Tooltip from './Tooltip.vue'
import TooltipContent from './TooltipContent.vue'
import TooltipTrigger from './TooltipTrigger.vue'

withDefaults(
  defineProps<{
    text?: string | null
    side?: TooltipContentProps['side']
    align?: TooltipContentProps['align']
    disabled?: boolean
    stable?: boolean
  }>(),
  {
    text: '',
    side: 'top',
    align: 'center',
    disabled: false,
    stable: false,
  },
)
</script>

<template>
  <Tooltip v-if="text && (stable || !disabled)" :disabled="disabled">
    <TooltipTrigger as-child>
      <slot />
    </TooltipTrigger>
    <TooltipContent
      :side="side"
      :align="align"
      :side-offset="6"
      class="whitespace-pre-wrap [overflow-wrap:anywhere]"
    >
      {{ text }}
    </TooltipContent>
  </Tooltip>
  <slot v-else />
</template>
