<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Search as SearchIcon, X } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

withDefaults(
  defineProps<{
    keyword?: string
    placeholder?: string
    searchWidth?: string
    showSearch?: boolean
    /** 宽屏搜索框从 searchWidth 起占满本行剩余空间，默认固定宽度 */
    fill?: boolean
    /** Keep the search input and small actions on one row, including on mobile. */
    inline?: boolean
  }>(),
  { searchWidth: '260px', showSearch: true, fill: false },
)

const emit = defineEmits<{
  'update:keyword': [value: string]
  search: []
  reset: []
}>()

const { t } = useI18n()

function onInput(event: Event): void {
  emit('update:keyword', (event.target as HTMLInputElement).value)
  if (!(event.target as HTMLInputElement).value) emit('reset')
}

function clear(): void {
  emit('update:keyword', '')
  emit('reset')
}
</script>

<template>
  <div class="flex items-center gap-2" :class="{ 'flex-wrap': !inline }">
    <div
      v-if="showSearch"
      class="relative w-full"
      :class="
        inline
          ? 'min-w-0 flex-1'
          : fill
          ? 'shrink-0 sm:grow sm:basis-[min(100%,var(--sf-search-w))]'
          : 'shrink-0 sm:w-[var(--sf-search-w)]'
      "
      :style="{ '--sf-search-w': searchWidth }"
    >
      <SearchIcon
        class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
      />
      <Input
        :model-value="keyword"
        class="h-9 pl-8 pr-8 text-[13px]"
        :placeholder="placeholder"
        @input="onInput"
        @keyup.enter="$emit('search')"
      />
      <button
        v-if="keyword"
        type="button"
        class="absolute right-0 top-1/2 grid h-9 w-8 -translate-y-1/2 place-items-center text-muted-foreground transition-colors hover:text-foreground"
        :aria-label="t('action.clearSearch')"
        @click="clear"
      >
        <X class="size-3.5" />
      </button>
    </div>
    <slot />
    <Button v-if="showSearch" size="toolbar" @click="$emit('search')">
      {{ t('action.search') }}
    </Button>
    <div v-if="!inline" class="flex-1" />
    <slot name="actions" />
  </div>
</template>
