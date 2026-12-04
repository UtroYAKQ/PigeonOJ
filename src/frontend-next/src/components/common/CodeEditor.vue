<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import { Loader2 } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

import type { ProblemLanguage } from '@/types'

/**
 * 代码编辑器入口壳：CodeMirror 6（约 200KB gz）不进题目页静态依赖。
 * 进入页面即异步加载（下载与挂载解耦），加载期间显示占位。
 */
const props = withDefaults(
  defineProps<{
    modelValue: string
    language: ProblemLanguage
    readOnly?: boolean
    autoHeight?: boolean
    /** 是否自带边框与圆角；外层需要统一框（如写题页编辑器+控制台一体）时传 false */
    bordered?: boolean
  }>(),
  { readOnly: false, autoHeight: false, bordered: true },
)
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()

const { t } = useI18n()

type EditorComponent = typeof import('./CodeEditorImpl.vue')['default']

const impl = shallowRef<EditorComponent | null>(null)
const loading = ref(false)

const placeholderStyle = computed(() =>
  props.autoHeight ? { height: '360px' } : undefined,
)

async function loadEditor(): Promise<void> {
  if (impl.value || loading.value) return
  loading.value = true
  try {
    const module = await import('./CodeEditorImpl.vue')
    impl.value = module.default
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  void loadEditor()
})
</script>

<template>
  <component
    :is="impl"
    v-if="impl"
    :model-value="props.modelValue"
    :language="props.language"
    :read-only="props.readOnly"
    :auto-height="props.autoHeight"
    :bordered="props.bordered"
    @update:model-value="emit('update:modelValue', $event)"
  />

  <div
    v-else
    class="flex w-full items-center justify-center bg-muted/20"
    :class="[
      autoHeight ? undefined : 'h-full min-h-0',
      bordered ? 'rounded-lg border border-border' : undefined,
    ]"
    :style="placeholderStyle"
  >
    <span class="flex items-center gap-2 text-[12.5px] text-muted-foreground">
      <Loader2 class="size-4 animate-spin" />
      {{ t('problems.detail.loadingEditor') }}
    </span>
  </div>
</template>