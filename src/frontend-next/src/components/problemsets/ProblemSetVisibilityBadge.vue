<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import ToneBadge from '@/components/common/ToneBadge.vue'
import { problemSetVisibilityKey, problemSetVisibilityTone } from '@/utils/visibilityLabel'

const props = defineProps<{ visibility: string }>()
const { t } = useI18n()

/** 公开 / 团队可见 info；组织可见 primary；私有 danger */
const tone = computed(() => problemSetVisibilityTone(props.visibility))
</script>

<template>
  <ToneBadge :tone="tone" :label="t(problemSetVisibilityKey(visibility))" />
</template>
