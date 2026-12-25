<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { Ellipsis } from '@lucide/vue'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import type { NavigationCrumb } from '@/router/navigationCrumbs'

defineProps<{ items: NavigationCrumb[] }>()
const { t } = useI18n()
</script>

<template>
  <DropdownMenu>
    <DropdownMenuTrigger as-child>
      <button
        type="button"
        class="grid size-6 place-items-center rounded-sm hover:bg-muted"
        :aria-label="t('breadcrumb.more')"
      >
        <Ellipsis class="size-4" aria-hidden="true" />
      </button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="start" class="max-w-[min(320px,calc(100vw-16px))]">
      <DropdownMenuItem v-for="entry in items" :key="entry.key" :disabled="!entry.to" as-child>
        <RouterLink v-if="entry.to" :to="entry.to" class="max-w-full break-all">{{
          entry.label
        }}</RouterLink>
        <span v-else class="max-w-full break-all">{{ entry.label }}</span>
      </DropdownMenuItem>
    </DropdownMenuContent>
  </DropdownMenu>
</template>
