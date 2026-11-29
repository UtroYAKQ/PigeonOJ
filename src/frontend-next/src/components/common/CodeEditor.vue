<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'
import { FileCode2, Loader2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { ProblemLanguage } from '@/types'

/**
 * Monaco 编辑器入口壳：Monaco（约 894KB gz）不再进题目页静态依赖。
 * - 只读展示 / 自适应高度编辑页：立即加载（本来就要用）
 * - 桌面写题：空闲预取，不阻塞题面与样例渲染
 * - 窄屏写题：点击占位再加载，只看题的用户不下载编辑器
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    language: ProblemLanguage
    readOnly?: boolean
    autoHeight?: boolean
  }>(),
  { readOnly: false, autoHeight: false },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const { t } = useI18n()

type EditorComponent = typeof import('./CodeEditorImpl.vue')['default']

const impl = shallowRef<EditorComponent | null>(null)
const loading = ref(false)
const isNarrow = useMediaQuery('(max-width: 640px)')

const placeholderStyle = computed(() =>
  props.autoHeight ? { height: '360px' } : undefined,
)

let idleHandle: number | undefined
let timeoutHandle: number | undefined

function cancelScheduled(): void {
  if (idleHandle !== undefined) {
    window.cancelIdleCallback(idleHandle)
    idleHandle = undefined
  }
  if (timeoutHandle !== undefined) {
    window.clearTimeout(timeoutHandle)
    timeoutHandle = undefined
  }
}

function scheduleLoad(): void {
  if (impl.value || loading.value) return
  if (typeof window.requestIdleCallback === 'function') {
    idleHandle = window.requestIdleCallback(
      () => {
        idleHandle = undefined
        void loadEditor()
      },
      { timeout: 1500 },
    )
    return
  }
  timeoutHandle = window.setTimeout(() => {
    timeoutHandle = undefined
    void loadEditor()
  }, 300)
}

async function loadEditor(): Promise<void> {
  if (impl.value || loading.value) return
  cancelScheduled()
  loading.value = true
  try {
    const module = await import('./CodeEditorImpl.vue')
    impl.value = module.default
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (props.readOnly || props.autoHeight) {
    void loadEditor()
    return
  }
  if (!isNarrow.value) scheduleLoad()
})

watch(isNarrow, (narrow) => {
  if (!narrow) scheduleLoad()
})

onBeforeUnmount(cancelScheduled)
</script>

<template>
  <component
    :is="impl"
    v-if="impl"
    :model-value="props.modelValue"
    :language="props.language"
    :read-only="props.readOnly"
    :auto-height="props.autoHeight"
    @update:model-value="emit('update:modelValue', $event)"
  />

  <div
    v-else
    class="flex w-full items-center justify-center rounded-lg border border-border bg-muted/20"
    :class="autoHeight ? undefined : 'h-full min-h-0'"
    :style="placeholderStyle"
  >
    <button
      v-if="isNarrow && !loading"
      type="button"
      class="flex flex-col items-center gap-2 px-4 py-6 text-[13px] text-muted-foreground transition-colors hover:text-foreground"
      @click="loadEditor"
    >
      <FileCode2 class="size-5" />
      {{ t('problems.detail.tapToLoadEditor') }}
    </button>
    <span v-else class="flex items-center gap-2 text-[12.5px] text-muted-foreground">
      <Loader2 class="size-4 animate-spin" />
      {{ t('problems.detail.loadingEditor') }}
    </span>
  </div>
</template>