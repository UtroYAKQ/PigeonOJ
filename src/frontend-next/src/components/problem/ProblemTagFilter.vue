<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Check, ChevronDown, Search } from '@lucide/vue'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { ProblemTagItem } from '@/types'

const props = defineProps<{ options: ProblemTagItem[] }>()
const tags = defineModel<string[]>({ required: true })
const { t } = useI18n()
const open = ref(false)
const keyword = ref('')
const MAX_SELECTED = 20
watch(open, (value) => {
  if (!value) keyword.value = ''
})

const options = computed(() => {
  const names = [...new Set([...props.options.map((tag) => tag.name), ...tags.value])]
  const query = keyword.value.trim().toLocaleLowerCase()
  return names.filter((name) => name.toLocaleLowerCase().includes(query))
})
const label = computed(() =>
  tags.value.length === 0
    ? t('problems.list.allTags')
    : tags.value.length === 1
      ? tags.value[0]
      : t('problems.list.selectedTags', { count: tags.value.length }),
)

function toggle(name: string): void {
  if (tags.value.includes(name)) {
    tags.value = tags.value.filter((tag) => tag !== name)
  } else if (tags.value.length < MAX_SELECTED) {
    tags.value = [...tags.value, name]
  }
}
</script>

<template>
  <Popover v-model:open="open">
    <PopoverTrigger as-child>
      <Button
        type="button"
        variant="outline"
        class="h-9 w-[154px] justify-between gap-1.5 px-2.5 text-[13px] font-normal"
        :aria-label="t('problems.list.tag')"
      >
        <span class="min-w-0 flex-1 truncate text-left">{{ label }}</span>
        <ChevronDown class="size-4 shrink-0 text-muted-foreground" />
      </Button>
    </PopoverTrigger>
    <PopoverContent
      align="start"
      class="w-[260px] max-w-[calc(100vw-24px)] max-h-[min(360px,var(--reka-popover-content-available-height))] gap-2 p-2"
      :aria-label="t('problems.list.tag')"
    >
      <div class="relative shrink-0">
        <Search
          class="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          v-model="keyword"
          :placeholder="t('problems.list.searchTags')"
          :aria-label="t('problems.list.searchTags')"
          class="h-8 pl-8 text-[13px]"
          autocomplete="off"
        />
      </div>
      <div
        class="flex min-h-0 flex-col gap-0.5 overflow-y-auto overscroll-contain"
        data-slot="tag-filter-options"
      >
        <button
          v-for="name in options"
          :key="name"
          type="button"
          role="checkbox"
          :aria-checked="tags.includes(name)"
          :disabled="!tags.includes(name) && tags.length >= MAX_SELECTED"
          class="flex shrink-0 items-center gap-2 rounded-sm px-2 py-1.5 text-left text-[13px] outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          @click="toggle(name)"
        >
          <span
            class="grid size-4 shrink-0 place-content-center rounded-sm border border-primary"
            :class="tags.includes(name) ? 'bg-primary text-primary-foreground' : ''"
          >
            <Check v-if="tags.includes(name)" class="size-3" />
          </span>
          <span class="min-w-0 break-words">{{ name }}</span>
        </button>
        <p v-if="!options.length" class="px-2 py-3 text-center text-[13px] text-muted-foreground">
          {{ t('problems.list.noMatchingTags') }}
        </p>
      </div>
      <div class="flex shrink-0 items-center justify-between gap-2 border-t border-border pt-2">
        <span class="text-xs text-muted-foreground">{{ t('problems.list.matchAllTags') }}</span>
        <Button type="button" variant="ghost" size="sm" :disabled="!tags.length" @click="tags = []">
          {{ t('problems.list.clearTags') }}
        </Button>
      </div>
    </PopoverContent>
  </Popover>
</template>
