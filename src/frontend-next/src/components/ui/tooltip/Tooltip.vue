<script setup lang="ts">
import type { TooltipRootEmits, TooltipRootProps } from 'reka-ui'
import { injectTooltipProviderContext, TooltipProvider, TooltipRoot, useForwardPropsEmits } from 'reka-ui'
import { defineComponent } from 'vue'

const props = defineProps<TooltipRootProps>()
const emits = defineEmits<TooltipRootEmits>()

const forwarded = useForwardPropsEmits(props, emits)

// The app provides a single shared delay; standalone views can still render without it.
const Passthrough = defineComponent({ setup: (_, { slots }) => () => slots.default?.() })
const Provider = injectTooltipProviderContext(null) ? Passthrough : TooltipProvider
</script>

<template>
  <Provider>
    <TooltipRoot v-slot="slotProps" data-slot="tooltip" v-bind="forwarded">
      <slot v-bind="slotProps" />
    </TooltipRoot>
  </Provider>
</template>
