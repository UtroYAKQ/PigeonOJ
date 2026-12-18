<script setup lang="ts">
import { TooltipHint } from '@/components/ui/tooltip'
import { computed, onBeforeUnmount, ref } from 'vue'
import { useEventListener, useMediaQuery } from '@vueuse/core'

const props = withDefaults(
  defineProps<{
    storageKey?: string
    /** 题面及工作区纵向排列，随页面自然滚动。 */
    stacked?: boolean
    min?: number
    max?: number
    /** 隐藏左栏纵向滚动条（仍可滚动），如写题页题面 */
    hideLeftScrollbar?: boolean
    /** 桌面端允许拖入左右边缘区吸附为单栏全屏 */
    snap?: boolean
    /** 吸附阈值（比例）：默认左右各 20% */
    snapThreshold?: number
    /** 全屏悬浮抓手的提示文案（可选） */
    snapHandleLabel?: string
  }>(),
  {
    storageKey: 'pigeonoj.split.ratio',
    min: 0.25,
    max: 0.75,
    hideLeftScrollbar: false,
    snap: false,
    snapThreshold: 0.2,
    snapHandleLabel: '',
  },
)

const isDesktop = useMediaQuery('(min-width: 900px)')
const canSplit = computed(() => isDesktop.value && !props.stacked)
const root = ref<HTMLElement>()
const ratio = ref(loadRatio())
let resizing = false

function loadRatio(): number {
  const raw = Number(localStorage.getItem(props.storageKey))
  return Number.isFinite(raw) && raw >= props.min && raw <= props.max ? raw : 0.5
}

function startResize(event: PointerEvent): void {
  if (!canSplit.value) return
  event.preventDefault()
  resizing = true
  document.body.classList.add('is-splitting')
}

function onPointerMove(event: PointerEvent): void {
  if (!resizing || !root.value) return
  const rect = root.value.getBoundingClientRect()
  const raw = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
  if (props.snap) {
    if (raw <= props.snapThreshold) ratio.value = 0
    else if (raw >= 1 - props.snapThreshold) ratio.value = 1
    else ratio.value = raw
    return
  }
  ratio.value = Math.min(props.max, Math.max(props.min, raw))
}

function endResize(): void {
  if (!resizing) return
  resizing = false
  document.body.classList.remove('is-splitting')
  if (ratio.value > 0 && ratio.value < 1) {
    localStorage.setItem(props.storageKey, String(ratio.value))
  }
}

const collapsedLeft = computed(() => canSplit.value && props.snap && ratio.value <= 0)
const collapsedRight = computed(() => canSplit.value && props.snap && ratio.value >= 1)

const gridStyle = computed(() => {
  if (!canSplit.value) return {}
  if (collapsedLeft.value) return { gridTemplateColumns: '0px 0px minmax(0, 1fr)' }
  if (collapsedRight.value) return { gridTemplateColumns: 'minmax(0, 1fr) 0px 0px' }
  const ratioPercent = ratio.value * 100
  return {
    gridTemplateColumns: `calc(${ratioPercent}% - ${ratio.value * 12}px) 12px minmax(0, 1fr)`,
  }
})

useEventListener(window, 'pointermove', onPointerMove)
useEventListener(window, 'pointerup', endResize)
useEventListener(window, 'pointercancel', endResize)
onBeforeUnmount(() => document.body.classList.remove('is-splitting'))
</script>

<template>
  <div
    ref="root"
    class="relative block"
    :class="stacked ? '' : 'min-[900px]:grid min-[900px]:h-full min-[900px]:items-stretch'"
    :style="gridStyle"
  >
    <section
      v-show="!collapsedLeft"
      class="min-h-0 min-w-0"
      :class="[
        !stacked && 'min-[900px]:col-start-1 min-[900px]:overflow-y-auto',
        !stacked && hideLeftScrollbar && 'scrollbar-none',
        !stacked && !collapsedRight && 'min-[900px]:pr-1',
      ]"
    >
      <slot name="left" />
    </section>

    <div
      v-if="canSplit && !collapsedLeft && !collapsedRight"
      class="group flex cursor-col-resize touch-none items-center justify-center"
      role="separator"
      aria-orientation="vertical"
      @pointerdown="startResize"
    >
      <div class="h-14 w-1 rounded-full bg-border transition-colors group-hover:bg-brand" />
    </div>

    <TooltipHint v-else-if="canSplit" :text="snapHandleLabel">
      <div
        class="group absolute top-1/2 z-20 flex h-16 w-3 -translate-y-1/2 cursor-col-resize touch-none items-center justify-center"
        :class="collapsedRight ? '-right-3' : '-left-3'"
        role="separator"
        aria-orientation="vertical"
        :aria-label="snapHandleLabel || undefined"
        @pointerdown="startResize"
      >
        <div class="h-14 w-1 rounded-full bg-border transition-colors group-hover:bg-brand" />
      </div>
    </TooltipHint>

    <section
      v-show="!collapsedRight"
      class="mt-4 min-h-0 min-w-0"
      :class="[
        !stacked && 'min-[900px]:col-start-3 min-[900px]:mt-0 min-[900px]:overflow-hidden',
        !stacked && !collapsedLeft && 'min-[900px]:pl-2',
      ]"
    >
      <slot name="right" />
    </section>
  </div>
</template>
