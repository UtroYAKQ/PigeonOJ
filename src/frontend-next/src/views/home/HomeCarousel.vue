<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useIntervalFn, useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'

import type { SiteBanner } from '@/types'
import { siteImageSrcset, siteImageUrl } from '@/utils/image'

const props = withDefaults(defineProps<{ banners: SiteBanner[]; interval?: number }>(), {
  interval: 5000,
})

const emit = defineEmits<{ open: [banner: SiteBanner] }>()
const { t } = useI18n()

const current = ref(0)
const count = computed(() => props.banners.length)
/** 已经加载过的图片保持挂载，避免切回时重新解码导致空窗 */
const loaded = ref(new Set<number>())
/** 手机内存与流量更紧张：只预取当前 + 下一张，桌面保留左右预取 */
const isNarrow = useMediaQuery('(max-width: 640px)')

const { pause, resume } = useIntervalFn(
  () => {
    if (count.value > 1) current.value = (current.value + 1) % count.value
  },
  () => props.interval,
  { immediate: count.value > 1 },
)

/** 手动切图后重新计时，避免刚点完圆点立刻又自动跳一张 */
function restart(): void {
  if (count.value <= 1) return
  pause()
  resume()
}

watch(
  () => props.banners.map((banner) => banner.image),
  (images, previous) => {
    if (previous && images.length === previous.length && images.every((image, index) => image === previous[index])) return
    const length = images.length
    current.value = 0
    loaded.value.clear()
    if (length > 1) resume()
    else pause()
  },
  { immediate: true },
)

/** 首屏只解码必要海报；切过的图保持挂载，切回不会闪空白 */
function shouldLoad(index: number): boolean {
  if (loaded.value.has(index) || index === current.value) return true
  if (count.value <= 1 || !loaded.value.has(current.value)) return false
  if (isNarrow.value) return index === (current.value + 1) % count.value
  if (count.value <= 2) return true
  const diff = Math.abs(index - current.value)
  return diff === 1 || diff === count.value - 1
}

async function markLoaded(index: number, event: Event): Promise<void> {
  const image = event.currentTarget as HTMLImageElement
  const imageUrl = props.banners[index]?.image
  // Let the main image finish decoding before neighbours start competing for resources.
  if (event.type === 'load' && typeof image.decode === 'function') {
    try { await image.decode() } catch { /* still settle decoder errors */ }
  }
  if (image.isConnected && imageUrl === props.banners[index]?.image) {
    loaded.value.add(index)
  }
}

function select(index: number): void {
  current.value = index
  restart()
}
</script>

<template>
  <div
    class="group relative h-full w-full overflow-hidden rounded-xl border border-border bg-surface"
  >
    <template v-for="(banner, index) in banners" :key="index">
      <Transition name="carousel-fade">
        <div
          v-show="index === current"
          class="absolute inset-0"
          :style="{ zIndex: index === current ? 2 : 1 }"
        >
          <component
            :is="banner.link ? 'button' : 'div'"
            :type="banner.link ? 'button' : undefined"
            class="relative block h-full w-full overflow-hidden text-left"
            :class="banner.link ? 'cursor-pointer' : 'cursor-default'"
            :aria-label="banner.title || undefined"
            @click="banner.link && emit('open', banner)"
          >
            <img
              v-if="shouldLoad(index)"
              :key="banner.image"
              :srcset="siteImageSrcset(banner.image)"
              sizes="(min-width: 1024px) min(1280px, calc(66.667vw - 43px)), (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)"
              :src="siteImageUrl(banner.image, isNarrow ? 640 : 1280)"
              :fetchpriority="index === current && !loaded.has(index) ? 'high' : 'low'"
              :alt="banner.title"
              class="h-full w-full object-contain lg:object-cover"
              decoding="async"
              @load="markLoaded(index, $event)"
              @error="markLoaded(index, $event)"
            />
            <div
              v-if="banner.title"
              class="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/60 via-black/20 to-transparent px-5 pb-4 pt-12 text-[14px] font-semibold text-white"
            >
              {{ banner.title }}
            </div>
          </component>
        </div>
      </Transition>
    </template>

    <template v-if="count > 1">
      <div class="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex flex-wrap items-center justify-center">
        <button
          v-for="(_, index) in banners"
          :key="`dot-${index}`"
          type="button"
          class="group/dot pointer-events-auto grid size-8 shrink-0 place-items-center rounded-full"
          :aria-current="index === current ? 'true' : undefined"
          :aria-label="t('home.slideIndex', { index: index + 1 })"
          @click.stop="select(index)"
        >
          <span
            aria-hidden="true"
            class="size-1.5 rounded-full transition-all"
            :class="index === current ? 'w-4 bg-white' : 'bg-white/50 group-hover/dot:bg-white/80'"
          />
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
/* 交叉淡入淡出：新图在上层淡入，旧图下层淡出，避免瞬切与空窗 */
.carousel-fade-enter-active,
.carousel-fade-leave-active {
  transition: opacity 420ms ease;
}
.carousel-fade-enter-from,
.carousel-fade-leave-to {
  opacity: 0;
}
</style>
