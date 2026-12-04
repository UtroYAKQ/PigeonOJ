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
  <!-- Logo 固定浅色底、不随主题反色，保证亮暗主题下品牌图形一致 -->
  <span class="grid shrink-0 place-items-center" :class="size === 'sm' ? 'size-8' : 'size-9'">
    <img
      v-if="logoUrl"
      :src="logoUrl"
      :alt="appStore.siteName"
      class="size-full rounded-md bg-[#f4f4f5] object-contain p-0.5"
    />
    <img
      v-else
      :src="DEFAULT_MARK"
      :alt="appStore.siteName"
      class="size-full rounded-md bg-[#f4f4f5] object-contain p-0.5"
    />
  </span>
</template>
