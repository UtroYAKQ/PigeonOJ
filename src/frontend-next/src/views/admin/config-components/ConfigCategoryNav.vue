<script setup lang="ts">
/**
 * 系统配置左侧分类导航：桌面端纵向列表，窄屏横向滚动标签。
 * 选中态用 shadcn 的 accent 令牌。
 */
import { TooltipHint } from '@/components/ui/tooltip'
import { ChevronRight } from '@lucide/vue'

import type { ConfigCategory } from '@/types'

defineProps<{
  categories: Array<{ value: ConfigCategory; label: string }>
  modelValue: ConfigCategory
}>()

const emit = defineEmits<{ 'update:modelValue': [value: ConfigCategory] }>()
</script>

<template>
  <nav
    class="flex gap-1 overflow-x-auto pb-2 lg:sticky lg:top-4 lg:w-full lg:flex-col lg:gap-0.5 lg:overflow-visible lg:border-r lg:border-border lg:pb-0 lg:pr-3"
  >
    <TooltipHint v-for="item in categories" :key="item.value" :text="item.label">
      <button
        type="button"
        class="flex shrink-0 items-center gap-2 rounded-md px-3 py-1.5 text-left text-[13px] transition-colors lg:w-full"
        :class="
          item.value === modelValue
            ? 'bg-accent font-medium text-accent-foreground'
            : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground'
        "
        :aria-current="item.value === modelValue ? 'true' : undefined"
        @click="emit('update:modelValue', item.value)"
      >
        <span class="truncate">{{ item.label }}</span>
        <ChevronRight
          v-if="item.value === modelValue"
          class="ml-auto hidden size-3.5 shrink-0 text-muted-foreground lg:block"
        />
      </button>
    </TooltipHint>
  </nav>
</template>
