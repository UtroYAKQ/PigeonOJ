<script setup lang="ts">
import { inject } from 'vue'
import { wrapTableText } from './table-text'
import { RouterLink, useRoute } from 'vue-router'
import { profilePath } from '@/router/contextNavigation'
import { TooltipHint } from '@/components/ui/tooltip'
import OverflowText from './OverflowText.vue'

defineOptions({ inheritAttrs: false })

const route = useRoute()
const inTable = inject(wrapTableText, false)

defineProps<{
  userId?: string | null
  nickname?: string | null
}>()
</script>

<template>
  <TooltipHint v-if="userId && nickname" :text="inTable || $slots.default ? undefined : nickname">
    <RouterLink
      v-bind="$attrs"
      :to="profilePath(route, userId)"
      :aria-label="nickname"
      class="inline-flex min-w-0 max-w-full items-center gap-2 rounded-sm align-middle transition-colors hover:text-primary focus-visible:ring-2 focus-visible:ring-ring"
      @click.stop
      @keydown.enter.stop
      @keydown.space.stop
    >
      <slot>
        <span :class="inTable ? 'min-w-0 whitespace-normal [overflow-wrap:anywhere]' : 'truncate'">{{ nickname }}</span>
      </slot>
    </RouterLink>
  </TooltipHint>
  <span v-else v-bind="$attrs" class="inline-flex min-w-0 max-w-full items-center gap-2 align-middle">
    <slot><OverflowText :text="nickname || '—'" /></slot>
  </span>
</template>
