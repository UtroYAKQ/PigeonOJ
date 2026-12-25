<script lang="ts">
// One observer reads geometry after layout; prop changes are coalesced into one frame.
const measurements = new WeakMap<Element, () => void>()
const pending = new Set<Element>()
let observer: ResizeObserver | undefined
let frame: number | undefined

function scheduleMeasurement(el: Element): void {
  pending.add(el)
  if (frame !== undefined) return
  frame = requestAnimationFrame(() => {
    frame = undefined
    const batch = [...pending]
    pending.clear()
    for (const target of batch) measurements.get(target)?.()
  })
}

function observeText(el: HTMLElement, measure: () => void): void {
  measurements.set(el, measure)
  if (typeof ResizeObserver !== 'undefined') {
    observer ??= new ResizeObserver((entries) => {
      for (const entry of entries) {
        pending.delete(entry.target)
        measurements.get(entry.target)?.()
      }
    })
    // The initial notification happens after layout, rather than each mounted cell
    // forcing synchronous layout while Vue is still inserting siblings.
    observer.observe(el)
  } else {
    scheduleMeasurement(el)
  }
}

function unobserveText(el: HTMLElement): void {
  pending.delete(el)
  measurements.delete(el)
  observer?.unobserve(el)
  if (!pending.size && frame !== undefined) {
    cancelAnimationFrame(frame)
    frame = undefined
  }
}
</script>

<script setup lang="ts">
import { computed, inject, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { wrapTableText } from './table-text'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'

defineOptions({ inheritAttrs: false })

const props = withDefaults(defineProps<{
  text?: string | null
  lines?: number
  /** Controls already reachable with Tab don't need a second tab stop. */
  focusable?: boolean
}>(), { text: '', lines: 1, focusable: true })

const inTable = inject(wrapTableText, false)
const target = ref<HTMLSpanElement>()
const clipped = ref(false)
const open = ref(false)
let focusControl: HTMLElement | null | undefined
const lineClamp = computed(() => props.lines > 1 ? { WebkitLineClamp: String(props.lines) } : undefined)

function measure(): void {
  const el = target.value
  clipped.value = Boolean(el && el.clientWidth > 0 && (
    el.scrollWidth > el.clientWidth || el.scrollHeight > el.clientHeight
  ))
  if (!clipped.value) open.value = false
}

function updateOpen(value: boolean): void {
  if (value) measure()
  open.value = value && clipped.value
}

function showOnControlFocus(): void {
  if (focusControl?.matches(':focus-visible')) updateOpen(true)
}

function hideOnControlBlur(): void {
  updateOpen(false)
}

onMounted(() => {
  if (inTable) return
  if (target.value) observeText(target.value, measure)
  if (!props.focusable) {
    focusControl = target.value?.parentElement?.closest<HTMLElement>(
      'a[href],button,summary,[role="button"],[role="link"]',
    )
    focusControl?.addEventListener('focus', showOnControlFocus)
    focusControl?.addEventListener('blur', hideOnControlBlur)
  }
})
onBeforeUnmount(() => {
  if (target.value) unobserveText(target.value)
  focusControl?.removeEventListener('focus', showOnControlFocus)
  focusControl?.removeEventListener('blur', hideOnControlBlur)
})
watch(() => [props.text, props.lines], () => {
  // Text/line changes can alter scrollWidth without changing the element box.
  if (!inTable && target.value) scheduleMeasurement(target.value)
}, { flush: 'post' })
</script>

<template>
  <span v-if="inTable" v-bind="$attrs" class="block min-w-0 max-w-full whitespace-normal [overflow-wrap:anywhere]">{{ text }}</span>
  <Tooltip v-else :open="open" @update:open="updateOpen">
    <TooltipTrigger as-child>
      <span
        ref="target"
        v-bind="$attrs"
        class="min-w-0 max-w-full rounded-sm focus-visible:ring-2 focus-visible:ring-ring"
        :class="lines > 1 ? 'overflow-hidden whitespace-normal [-webkit-box-orient:vertical] [display:-webkit-box]' : 'block truncate'"
        :style="lineClamp"
        :tabindex="focusable && clipped ? 0 : undefined"
        @pointerenter="measure"
        @focus="measure"
      >{{ text }}</span>
    </TooltipTrigger>
    <TooltipContent
      v-if="clipped && text"
      :side-offset="6"
      class="whitespace-pre-wrap [overflow-wrap:anywhere]"
    >{{ text }}</TooltipContent>
  </Tooltip>
</template>
