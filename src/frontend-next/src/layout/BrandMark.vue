<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useAppStore } from '@/stores/app'
import { isRenderableLogo } from '@/utils/logo'

// 同一份默认图片在构建时嵌入，避免默认 Logo 依赖额外静态路径的 HTTP 请求。
import defaultMark from '../../public/brand/pigeon-mark.png?inline'

withDefaults(defineProps<{ size?: 'sm' | 'md' }>(), { size: 'md' })

const appStore = useAppStore()
const customLogoUrl = computed(() =>
  isRenderableLogo(appStore.siteConfig.logo) ? appStore.siteConfig.logo : '',
)
const failedUrl = ref('')
const imageUrl = computed(() =>
  customLogoUrl.value && customLogoUrl.value !== failedUrl.value ? customLogoUrl.value : defaultMark,
)

watch(customLogoUrl, () => {
  failedUrl.value = ''
})

function onImageError(event: Event): void {
  const src = (event.currentTarget as HTMLImageElement).getAttribute('src')
  if (src && src === customLogoUrl.value) failedUrl.value = src
}
</script>

<template>
  <!-- 站点品牌 Logo 跟随主题：亮色保留原色，暗色反色并换成暗底；
       团队 / 比赛 Logo 仍固定浅色底，不受影响 -->
  <span
    class="grid shrink-0 place-items-center rounded-md bg-muted/60 transition-colors dark:bg-muted/30"
    :class="size === 'sm' ? 'size-8' : 'size-9'"
  >
    <img
      :key="imageUrl"
      :src="imageUrl"
      :alt="appStore.siteName"
      class="size-full rounded-md object-contain p-0.5 transition-[filter] duration-200 dark:invert"
      @error="onImageError"
    />
  </span>
</template>
