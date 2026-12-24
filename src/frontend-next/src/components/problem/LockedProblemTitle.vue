<script setup lang="ts">
import { LockKeyhole } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import { TooltipHint } from '@/components/ui/tooltip'

withDefaults(defineProps<{
  title?: string | null
  /** 错题本已有独立的锁定状态列，不重复显示图标。 */
  showLock?: boolean
  /** 错题本锁定行打开提示弹窗，标题点击也应交给行处理。 */
  allowRowClick?: boolean
}>(), { showLock: true, allowRowClick: false })

const { t } = useI18n()
</script>

<template>
  <TooltipHint :text="t('wrongBook.lockedHint')">
    <span
      class="inline-flex min-w-0 max-w-full items-center gap-1.5 font-medium text-foreground"
      @click="!allowRowClick && $event.stopPropagation()"
    >
      <LockKeyhole
        v-if="showLock"
        class="size-3.5 shrink-0 text-muted-foreground"
        role="img"
        :aria-label="t('wrongBook.locked')"
      />
      <span class="min-w-0 whitespace-normal [overflow-wrap:anywhere]">{{ title || t('wrongBook.locked') }}</span>
    </span>
  </TooltipHint>
</template>
