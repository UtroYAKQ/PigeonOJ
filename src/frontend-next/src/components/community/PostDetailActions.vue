<script setup lang="ts">
import { Flag, PenLine, Trash2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import IconActionButton from '@/components/common/IconActionButton.vue'
import { Button } from '@/components/ui/button'
import { TooltipHint } from '@/components/ui/tooltip'

defineProps<{
  canReport: boolean
  canRemove: boolean
  removeLabel: string
  editLabel?: string
}>()

const emit = defineEmits<{ report: []; remove: []; edit: [] }>()
const { t } = useI18n()
</script>

<template>
  <span v-if="canReport || canRemove || editLabel" class="inline-flex shrink-0 items-center gap-0.5">
    <TooltipHint v-if="canReport" :text="t('community.report.short')">
      <Button
        variant="ghost"
        size="icon-xs"
        class="text-muted-foreground"
        :aria-label="t('community.report.short')"
        @click="emit('report')"
      >
        <Flag aria-hidden="true" class="size-3.5" />
      </Button>
    </TooltipHint>
    <TooltipHint v-if="canRemove" :text="removeLabel">
      <Button
        variant="ghost"
        size="icon-xs"
        class="text-muted-foreground hover:bg-destructive/10 hover:text-destructive dark:hover:bg-destructive/20"
        :aria-label="removeLabel"
        @click="emit('remove')"
      >
        <Trash2 aria-hidden="true" class="size-3.5" />
      </Button>
    </TooltipHint>
    <IconActionButton v-if="editLabel" :icon="PenLine" :label="editLabel" @click="emit('edit')" />
  </span>
</template>
