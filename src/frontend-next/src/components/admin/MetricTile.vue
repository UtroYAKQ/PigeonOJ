<script setup lang="ts">
/** 服务器状态页的紧凑指标格（label + 数值 + 可选说明）。 */
import type { Component } from 'vue'

withDefaults(
  defineProps<{
    label: string
    value: string
    hint?: string
    icon?: Component
  }>(),
  { hint: '' },
)
</script>

<template>
  <div class="rounded-md border border-border px-2.5 py-2">
    <div class="flex items-center gap-1 text-[11px] text-muted-foreground">
      <component :is="icon" v-if="icon" class="size-3" :stroke-width="1.8" />
      {{ label }}
    </div>
    <div class="mt-0.5 text-[13px] font-medium tabular-nums">{{ value }}</div>
    <p v-if="hint" class="mt-0.5 text-[11px] leading-4 text-muted-foreground">{{ hint }}</p>
  </div>
</template>