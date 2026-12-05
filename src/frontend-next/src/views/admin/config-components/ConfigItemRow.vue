<script setup lang="ts">
/**
 * 系统配置行（shadcn 设置项样式）：左侧键名 + 说明 + 变更信息，右侧当前值摘要 + 编辑图标按钮。
 * 值摘要悬停用 TooltipHint（禁止原生 title）；编辑走 IconActionButton 统一图标按钮。
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { Pencil } from '@lucide/vue'

import IconActionButton from '@/components/common/IconActionButton.vue'
import { TooltipHint } from '@/components/ui/tooltip'
import { formatDateTime } from '@/utils/format'
import type { SystemConfigItem } from '@/types'
import { describeConfigValue } from './config-meta'

const props = defineProps<{ item: SystemConfigItem }>()
const emit = defineEmits<{ edit: [] }>()

const { t } = useI18n()
const summary = computed(() => describeConfigValue(props.item))
</script>

<template>
  <div class="flex flex-col gap-2.5 py-4 sm:flex-row sm:items-start sm:justify-between sm:gap-6">
    <div class="min-w-0 flex-1">
      <code class="break-all text-sm font-medium text-foreground">{{ item.config_key }}</code>
      <p v-if="item.description" class="mt-1 text-[13px] leading-5 text-muted-foreground">
        {{ item.description }}
      </p>
      <p
        class="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[12px] leading-4 text-muted-foreground/70"
      >
        <span>{{ t('config.updater') }}: {{ item.updated_by ?? '—' }}</span>
        <span aria-hidden="true">·</span>
        <span>{{ t('config.updatedAt') }}: {{ formatDateTime(item.updated_at) }}</span>
      </p>
    </div>

    <div class="flex items-center gap-2 sm:shrink-0 sm:pt-0.5">
      <TooltipHint :text="summary">
        <span
          class="inline-block max-w-[220px] truncate rounded-md bg-muted/60 px-2 py-1 text-[12.5px] text-muted-foreground sm:max-w-[280px]"
        >
          {{ summary }}
        </span>
      </TooltipHint>
      <IconActionButton :icon="Pencil" :label="t('action.edit')" @click="emit('edit')" />
    </div>
  </div>
</template>
