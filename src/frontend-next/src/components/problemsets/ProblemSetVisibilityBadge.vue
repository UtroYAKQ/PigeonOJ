<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ToneBadge from '@/components/common/ToneBadge.vue'
import type { TagType } from '@/constants/dict'
import { problemSetVisibilityKey } from '@/utils/visibilityLabel'

const props = defineProps<{ visibility: string }>()
const { t } = useI18n()

/** 公开 / 团队可见 info；组织可见 primary；私有 danger */
const tone = computed<TagType>(() => {
  if (props.visibility === 'public' || props.visibility === 'team_visible') return 'info'
  if (props.visibility === 'org_visible') return 'primary'
  return 'danger'
})
</script>

<template>
  <ToneBadge :tone="tone" :label="t(problemSetVisibilityKey(visibility))" />
</template>
