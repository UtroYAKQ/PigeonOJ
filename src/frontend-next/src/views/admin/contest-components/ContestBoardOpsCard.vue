<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Eye, Loader2, Snowflake } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import ContestToolCard from './ContestToolCard.vue'

defineProps<{
  canUnfreeze: boolean
  canViewRealBoard: boolean
  unfreezing: boolean
  disabledHint: string
}>()

defineEmits<{ unfreeze: []; viewRealBoard: [] }>()

const { t } = useI18n()
</script>

<template>
  <ContestToolCard :title="t('contests.tools.boardOps')" :hint="t('contests.tools.realBoardHint')">
    <div class="flex flex-wrap gap-2">
      <Button
        variant="outline"
        size="sm"
        :disabled="!canViewRealBoard"
        @click="$emit('viewRealBoard')"
      >
        <Eye class="size-3.5" />
        {{ t('contests.tools.realBoard') }}
      </Button>
      <Button
        variant="outline"
        size="sm"
        :disabled="!canUnfreeze || unfreezing"
        @click="$emit('unfreeze')"
      >
        <Loader2 v-if="unfreezing" class="size-3.5 animate-spin" />
        <Snowflake v-else class="size-3.5" />
        {{ t('contests.detail.unfreeze') }}
      </Button>
    </div>
    <p v-if="!canViewRealBoard" class="text-[12px] text-muted-foreground">
      {{ t('contests.tools.realBoardDisabled') }}
    </p>
    <p v-if="!canUnfreeze" class="text-[12px] text-muted-foreground">{{ disabledHint }}</p>
  </ContestToolCard>
</template>