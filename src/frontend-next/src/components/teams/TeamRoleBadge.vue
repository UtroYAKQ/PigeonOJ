<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ToneBadge from '@/components/common/ToneBadge.vue'
import type { Tone } from '@/components/common/tone'
import type { TeamRoleType } from '@/types'

const props = withDefaults(defineProps<{ role: TeamRoleType; dot?: boolean }>(), { dot: true })
const { t } = useI18n()

/** 角色始终保留文本与色调；是否显示色点由使用场景决定。 */
const tone = computed<Tone>(() => {
  if (props.role === 'creator') return 'warning'
  if (props.role === 'admin') return 'info'
  return 'default'
})
</script>

<template>
  <ToneBadge :tone="tone" :label="t(`teams.role.${role}`)" :dot="dot" />
</template>