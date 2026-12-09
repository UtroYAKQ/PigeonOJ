<script setup lang="ts">
import type { TabsListProps } from 'reka-ui'

import type { HTMLAttributes } from 'vue'
import { reactiveOmit } from '@vueuse/core'
import { cn } from 'cn'
import { TabsList, useForwardProps } from 'reka-ui'

const props = defineProps<
  TabsListProps & { class?: HTMLAttributes['class']; variant?: 'default' | 'line' }
>()

const delegatedProps = reactiveOmit(props, 'class', 'variant')

const forwardedProps = useForwardProps(delegatedProps)
</script>

<template>
  <TabsList
    data-slot="tabs-list"
    :data-variant="props.variant ?? 'default'"
    v-bind="forwardedProps"
    :class="
      cn(
        'group/tabs-list inline-flex w-fit items-center justify-center text-muted-foreground',
        props.variant === 'line'
          ? 'h-9 gap-3 rounded-none border-b border-border bg-transparent p-0'
          : 'h-8 rounded-lg bg-muted p-[3px]',
        props.class,
      )
    "
  >
    <slot />
  </TabsList>
</template>