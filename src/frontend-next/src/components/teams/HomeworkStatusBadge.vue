<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ToneBadge from '@/components/common/ToneBadge.vue'
import type { Tone } from '@/components/common/tone'

const props = defineProps<{
  startsAt: string
  dueAt: string
  /** 父级推进的当前时间戳；缺省按渲染时刻判定 */
  now?: number
}>()

const { t } = useI18n()

const meta = computed<{ label: string; tone: Tone; pulse: boolean }>(() => {
  const now = props.now ?? Date.now()
  if (now < Date.parse(props.startsAt)) {
    return { label: t('teams.hw.wait'), tone: 'info', pulse: false }
  }
  if (now < Date.parse(props.dueAt)) {
    return { label: t('teams.hw.open'), tone: 'success', pulse: true }
  }
  return { label: t('teams.hw.closed'), tone: 'default', pulse: false }
})
</script>

<template>
  <ToneBadge :tone="meta.tone" :label="meta.label" dot :pulse="meta.pulse" />
</template>
