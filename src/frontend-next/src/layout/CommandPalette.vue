<script setup lang="ts">
import { XIcon } from '@lucide/vue'
import { DialogClose } from 'reka-ui'
import { Button } from '@/components/ui/button'
import OverflowText from '@/components/common/OverflowText.vue'
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { DialogDescription, DialogTitle } from '@/components/ui/dialog'

import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem as CommandItemRow,
  CommandList,
} from '@/components/ui/command'

export interface CommandItem {
  key: string
  label: string
  group: string
  icon?: unknown
  run: () => void
}

const props = defineProps<{ items: CommandItem[] }>()
const { t } = useI18n()
const open = defineModel<boolean>('open', { required: true })

const grouped = computed(() => {
  const order: string[] = []
  const groups = new Map<string, CommandItem[]>()
  for (const item of props.items) {
    if (!groups.has(item.group)) {
      groups.set(item.group, [])
      order.push(item.group)
    }
    groups.get(item.group)!.push(item)
  }
  return order.map((group) => ({ group, items: groups.get(group)! }))
})

function choose(item: CommandItem): void {
  item.run()
  open.value = false
}
</script>

<template>
  <CommandDialog v-model:open="open">
    <DialogTitle class="sr-only">{{ t('app.searchMenu') }}</DialogTitle>
    <DialogDescription class="sr-only">{{ t('app.commandHint') }}</DialogDescription>
    <CommandInput :placeholder="t('app.searchMenuPlaceholder')">
      <template #trailing>
        <DialogClose as-child>
          <Button variant="ghost" size="icon-sm" class="ml-2">
            <XIcon />
            <span class="sr-only">Close</span>
          </Button>
        </DialogClose>
      </template>
    </CommandInput>
    <CommandList>
      <CommandEmpty>{{ t('app.noMatchingMenu') }}</CommandEmpty>
      <CommandGroup v-for="group in grouped" :key="group.group" :heading="group.group">
        <CommandItemRow
          v-for="item in group.items"
          :key="item.key"
          :value="item.key"
          @select="choose(item)"
        >
          <component :is="item.icon" v-if="item.icon" :stroke-width="1.8" />
          <OverflowText class="min-w-0 flex-1 truncate" :text="item.label" :focusable="false" />
        </CommandItemRow>
      </CommandGroup>
    </CommandList>
  </CommandDialog>
</template>
