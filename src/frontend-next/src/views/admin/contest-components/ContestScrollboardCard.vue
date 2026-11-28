<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { MonitorPlay } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import ContestToolCard from './ContestToolCard.vue'

const props = defineProps<{ canScrollboard: boolean; isAcm: boolean }>()

defineEmits<{ open: [] }>()

const { t } = useI18n()

/** 滚榜仅支持 ACM；赛制不符时优先给出赛制说明，而不是「赛后可用」。 */
const disabledHint = computed(() =>
  props.isAcm ? t('contests.tools.scrollboardDisabled') : t('contests.tools.scrollboardAcmOnly'),
)
</script>

<template>
  <ContestToolCard
    :title="t('contests.tools.scrollboard')"
    :hint="t('contests.tools.scrollboardHint')"
  >
    <Button
      variant="outline"
      size="sm"
      class="self-start"
      :disabled="!canScrollboard || !isAcm"
      @click="$emit('open')"
    >
      <MonitorPlay class="size-3.5" />
      {{ t('contests.tools.scrollboardOpen') }}
    </Button>
    <p v-if="!canScrollboard || !isAcm" class="text-[12px] text-muted-foreground">
      {{ disabledHint }}
    </p>
  </ContestToolCard>
</template>
