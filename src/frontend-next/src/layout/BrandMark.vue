<script setup lang="ts">
import { computed } from 'vue'

import { useAppStore } from '@/stores/app'
import { isRenderableLogo } from '@/utils/logo'

const DEFAULT_MARK = '/brand/pigeon-mark.png'

withDefaults(defineProps<{ size?: 'sm' | 'md' }>(), { size: 'md' })

const appStore = useAppStore()
const logoUrl = computed(() =>
  isRenderableLogo(appStore.siteConfig.logo) ? appStore.siteConfig.logo : '',
)
</script>

<template>
  <!-- 站点品牌 Logo 跟随主题：亮色保留原色，暗色反色并换成暗底；
       团队 / 比赛 Logo 仍固定浅色底，不受影响 -->
  <span
    class="grid shrink-0 place-items-center rounded-md bg-muted/60 transition-colors dark:bg-muted/30"
    :class="size === 'sm' ? 'size-8' : 'size-9'"
  >
    <img
      v-if="logoUrl"
      :src="logoUrl"
      :alt="appStore.siteName"
      class="size-full rounded-md object-contain p-0.5 transition-[filter] duration-200 dark:invert"
    />
    <img
      v-else
      :src="DEFAULT_MARK"
      :alt="appStore.siteName"
      class="size-full rounded-md object-contain p-0.5 transition-[filter] duration-200 dark:invert"
    />
  </span>
</template>
