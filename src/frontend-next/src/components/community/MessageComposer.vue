<script setup lang="ts">
import { ref, nextTick, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { onClickOutside, useEventListener } from '@vueuse/core'
import { Loader2, Send, Smile } from '@lucide/vue'
import { InputGroup } from '@/components/ui/input-group'
import { Button } from '@/components/ui/button'

const props = defineProps<{ busy: boolean; disabled?: boolean; empty?: boolean; label: string }>()
const emit = defineEmits<{ emoji: [value: string]; send: [] }>()
const { t } = useI18n()
const panelId = useId()
const anchor = ref<HTMLElement>()
const panel = ref<HTMLElement>()
const open = ref(false)
const position = ref<{ left: string; top?: string; bottom?: string; maxHeight: string }>()
const BASIC_EMOJIS = [
  '😀',
  '😄',
  '😁',
  '😆',
  '😅',
  '😂',
  '🤣',
  '😊',
  '😇',
  '🙂',
  '😉',
  '😍',
  '🥰',
  '😘',
  '😋',
  '😜',
  '🤪',
  '😝',
  '🤗',
  '🤔',
  '🤨',
  '😐',
  '😶',
  '🙄',
  '😏',
  '😥',
  '😮',
  '😯',
  '😴',
  '😌',
  '🥳',
  '😎',
  '🤓',
  '🧐',
  '👍',
  '👎',
  '👏',
  '🙏',
  '💪',
  '🤝',
  '👋',
  '❤️',
  '🔥',
  '🎉',
  '✅',
  '❌',
  '⭐',
  '💯',
]

function close() {
  open.value = false
}
function escape() {
  close()
  anchor.value?.querySelector('button')?.focus({ preventScroll: true })
}
function toggle(event: MouseEvent) {
  if (open.value) return close()
  const rect = anchor.value!.getBoundingClientRect()
  const left = Math.max(8, Math.min(rect.left, window.innerWidth - 288))
  const above = rect.top
  const below = window.innerHeight - rect.bottom
  position.value = {
    left: left + 'px',
    ...(above >= below
      ? { bottom: window.innerHeight - rect.top + 6 + 'px' }
      : { top: rect.bottom + 6 + 'px' }),
    maxHeight: Math.max(48, Math.max(above, below) - 14) + 'px',
  }
  open.value = true
  if (event.detail === 0)
    void nextTick(() => panel.value?.querySelector('button')?.focus({ preventScroll: true }))
}
function select(emoji: string) {
  if (!open.value || props.disabled || props.busy) return
  close()
  emit('emoji', emoji)
}
onClickOutside(panel, close, { ignore: [anchor] })
useEventListener(window, 'resize', close)
useEventListener(window, 'keydown', (event) => {
  if (open.value && event.key === 'Escape') {
    if (panel.value?.contains(document.activeElement)) escape()
    else close()
  }
})
useEventListener(
  window,
  'scroll',
  (event) => {
    if (open.value && (!(event.target instanceof Node) || !panel.value?.contains(event.target)))
      close()
  },
  { capture: true, passive: true },
)
watch(() => props.disabled || props.busy, close)
</script>

<template>
  <InputGroup class="min-w-0 flex-1 flex-col items-stretch">
    <slot />
    <div class="flex items-center justify-between gap-2 border-t border-border/60 px-2 py-1">
      <div class="flex items-center gap-0.5">
        <div ref="anchor" class="flex">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            class="size-7"
            :disabled="disabled || busy"
            :aria-label="t('community.comment.emoji')"
            :aria-expanded="open"
            :aria-controls="panelId"
            @mousedown.prevent
            @click="toggle"
          >
            <Smile class="size-4" />
          </Button>
        </div>
        <slot name="tools" />
      </div>
      <Button
        type="button"
        size="sm"
        class="h-7 px-3"
        :disabled="busy || disabled || empty"
        @mousedown.prevent
        @click="emit('send')"
      >
        <Loader2 v-if="busy" class="size-3.5 animate-spin" />
        <Send v-else class="size-3.5" />
        {{ label }}
      </Button>
    </div>
  </InputGroup>
  <!-- Keep the grid mounted between openings. Teleport avoids clipping in the chat scroller. -->
  <Teleport to="body">
    <div
      v-show="open"
      :id="panelId"
      ref="panel"
      :style="position"
      role="group"
      :aria-label="t('community.comment.emoji')"
      class="fixed z-50 w-[280px] max-w-[calc(100vw-16px)] overflow-y-auto overscroll-contain rounded-lg border bg-popover p-2 shadow-lg"
      @mousedown.prevent
    >
      <div v-once class="grid grid-cols-8 gap-0.5">
        <button
          v-for="emoji in BASIC_EMOJIS"
          :key="emoji"
          type="button"
          class="flex h-8 items-center justify-center rounded text-[20px] leading-none hover:bg-muted focus-visible:bg-muted"
          @click="select(emoji)"
        >
          {{ emoji }}
        </button>
      </div>
    </div>
  </Teleport>
</template>
