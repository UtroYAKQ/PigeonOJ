<script setup lang="ts">
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronDown, ChevronUp, Trash2 } from '@lucide/vue'

import ToneBadge from '@/components/common/ToneBadge.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { TooltipHint } from '@/components/ui/tooltip'

/** 样例 / 测试点卡片：编号 + 可选名称 + 输入输出（+ 样例解释）与删除 */
const props = withDefaults(
  defineProps<{
    index: number
    /** 样例卡片用强调序号，正式测试点用中性序号，一眼区分两类卡片 */
    accent?: boolean
    optionalOutput?: boolean
    nameEditable?: boolean
    staged?: boolean
    showExplanation?: boolean
  }>(),
  { accent: false, nameEditable: false, staged: false, showExplanation: false },
)

const emit = defineEmits<{ remove: [] }>()

const name = defineModel<string>('name', { default: '' })
const input = defineModel<string>('input', { required: true })
const output = defineModel<string | null>('output', { required: true })
const hasOutput = computed({
  get: () => output.value !== null,
  set: (enabled: boolean) => { output.value = enabled ? '' : null },
})
const explanation = defineModel<string>('explanation', { default: '' })

const { t } = useI18n()

/**
 * 内容较长时默认折叠为截断预览：textarea 会随内容自适应高度，
 * 大测试点直出会把页面拉得极长且拖慢渲染；展开后才渲染完整可编辑内容。
 */
const FOLD_LINES = 8
const FOLD_CHARS = 400

interface ContentPreview {
  text: string
  truncated: boolean
}

function makePreview(value: string): ContentPreview {
  const text = value.split('\n').slice(0, FOLD_LINES).join('\n').slice(0, FOLD_CHARS)
  return { text, truncated: text !== value }
}

const previews = computed(() => ({
  input: makePreview(input.value),
  output: makePreview(output.value ?? ''),
  explanation: makePreview(explanation.value),
}))

const foldable = computed(
  () =>
    previews.value.input.truncated ||
    previews.value.output.truncated ||
    previews.value.explanation.truncated,
)

const expanded = ref(false)
const folded = computed(() => foldable.value && !expanded.value)
</script>

<template>
  <div class="rounded-lg border border-border bg-muted/30 p-3">
    <div class="flex flex-wrap items-center gap-2.5">
      <span
        class="grid size-6 shrink-0 place-items-center rounded-md border text-[12px] font-semibold tabular-nums"
        :class="
          props.accent
            ? 'border-foreground/15 bg-foreground text-background'
            : 'border-border bg-card text-muted-foreground'
        "
      >
        {{ props.index + 1 }}
      </span>
      <Input
        v-if="props.nameEditable"
        v-model="name"
        class="h-8 w-[180px] text-[12.5px]"
        :placeholder="t('problems.create.caseName')"
      />
      <ToneBadge v-if="props.staged" tone="warning" :label="t('problems.create.stagedBadge')" />
      <label v-if="optionalOutput" class="flex cursor-pointer items-center gap-1.5 text-[13px]">
        <input v-model="hasOutput" type="checkbox" class="accent-primary" />
        {{ t('problems.sqlite.withOut') }}
      </label>
      <span v-if="optionalOutput && !output" class="text-xs text-muted-foreground">
        {{ t(hasOutput ? 'problems.sqlite.emptyOut' : 'problems.sqlite.noOut') }}
      </span>
      <div class="flex-1" />
      <Button
        v-if="foldable"
        variant="ghost"
        size="xs"
        class="text-muted-foreground"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        <ChevronUp v-if="expanded" class="size-3.5" />
        <ChevronDown v-else class="size-3.5" />
        {{
          expanded ? t('problems.create.collapseContent') : t('problems.create.expandContent')
        }}
      </Button>
      <TooltipHint :text="t('problems.create.removeCase')">
        <Button
          variant="ghost"
          size="icon-xs"
          class="text-muted-foreground hover:text-destructive"
          :aria-label="t('problems.create.removeCase')"
          @click="emit('remove')"
        >
          <Trash2 class="size-3.5" />
        </Button>
      </TooltipHint>
    </div>

    <div v-if="folded" class="mt-3 grid gap-3" :class="{ 'md:grid-cols-2': hasOutput }">
      <div class="min-w-0">
        <p class="mb-1 text-[11px] text-muted-foreground">
          {{ t('problems.create.inputContent') }}
        </p>
        <pre
          class="max-h-[150px] overflow-hidden whitespace-pre-wrap break-all rounded-md border border-border bg-card px-2.5 py-2 font-mono text-[12.5px] leading-5 text-muted-foreground"
          :aria-label="t('problems.create.inputContent')"
          >{{ previews.input.text }}<span v-if="previews.input.truncated">…</span></pre
        >
      </div>
      <div v-if="hasOutput" class="min-w-0">
        <p class="mb-1 text-[11px] text-muted-foreground">
          {{ t('problems.create.outputContent') }}
        </p>
        <pre
          class="max-h-[150px] overflow-hidden whitespace-pre-wrap break-all rounded-md border border-border bg-card px-2.5 py-2 font-mono text-[12.5px] leading-5 text-muted-foreground"
          :aria-label="t('problems.create.outputContent')"
          >{{ previews.output.text }}<span v-if="previews.output.truncated">…</span></pre
        >
      </div>
    </div>

    <div v-else class="mt-3 grid gap-3" :class="{ 'md:grid-cols-2': hasOutput }">
      <Textarea
        v-model="input"
        :rows="3"
        class="min-h-[84px] resize-y font-mono text-[12.5px] leading-5"
        :placeholder="t('problems.create.inputContent')"
        :aria-label="t('problems.create.inputContent')"
      />
      <Textarea
        v-if="output !== null"
        v-model="output"
        :rows="3"
        class="min-h-[84px] resize-y font-mono text-[12.5px] leading-5"
        :placeholder="t('problems.create.outputContent')"
        :aria-label="t('problems.create.outputContent')"
      />
    </div>

    <template v-if="props.showExplanation">
      <div v-if="folded && explanation.trim()" class="mt-3 min-w-0">
        <p class="mb-1 text-[11px] text-muted-foreground">{{ t('problems.detail.explanation') }}</p>
        <pre
          class="max-h-[120px] overflow-hidden whitespace-pre-wrap break-all rounded-md border border-border bg-card px-2.5 py-2 text-[12.5px] leading-5 text-muted-foreground"
          :aria-label="t('problems.detail.explanation')"
          >{{ previews.explanation.text }}<span v-if="previews.explanation.truncated">…</span></pre
        >
      </div>
      <Textarea
        v-else-if="!folded"
        v-model="explanation"
        :rows="2"
        class="mt-3 min-h-[56px] resize-y text-[12.5px] leading-5"
        :placeholder="t('problems.create.explanationPlaceholder')"
        :aria-label="t('problems.create.explanationPlaceholder')"
      />
    </template>
  </div>
</template>
