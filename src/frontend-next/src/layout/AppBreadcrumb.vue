<script setup lang="ts">
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { ChevronLeft } from '@lucide/vue'
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from '@/components/ui/breadcrumb'
import OverflowText from '@/components/common/OverflowText.vue'
import BreadcrumbAncestors from './BreadcrumbAncestors.vue'
import type { NavigationCrumb } from '@/router/navigationCrumbs'

const props = defineProps<{ items: NavigationCrumb[]; hideDesktopSingle?: boolean }>()
const { t } = useI18n()
const current = computed(() => props.items.at(-1))
const parent = computed(() =>
  props.items
    .slice(0, -1)
    .reverse()
    .find((item) => item.to),
)
const mobileAncestors = computed(() =>
  props.items.slice(0, -1).filter((item) => item.key !== parent.value?.key),
)
const compactAncestors = computed(() => props.items.slice(0, -1).filter((item) => item.to))
const middle = computed(() => (props.items.length > 3 ? props.items.slice(1, -2) : []))
const desktopItems = computed(() =>
  middle.value.length ? [props.items[0], ...props.items.slice(-2)] : props.items,
)
</script>

<template>
  <Breadcrumb
    v-if="current"
    :aria-label="t('breadcrumb.navigation')"
    class="min-w-0 flex-1"
    :class="hideDesktopSingle && items.length === 1 ? 'lg:hidden' : ''"
  >
    <BreadcrumbList class="hidden min-w-0 flex-nowrap gap-1 sm:flex sm:gap-1.5">
      <template v-for="(item, index) in desktopItems" :key="item.key">
        <BreadcrumbSeparator v-if="index" class="shrink-0" />
        <template v-if="middle.length && index === 1">
          <BreadcrumbItem class="shrink-0">
            <BreadcrumbAncestors :items="middle" />
          </BreadcrumbItem>
          <BreadcrumbSeparator class="shrink-0" />
        </template>
        <BreadcrumbItem class="min-w-0 max-w-48">
          <BreadcrumbPage v-if="item.key === current.key" class="block min-w-0"
            ><OverflowText :text="item.label"
          /></BreadcrumbPage>
          <BreadcrumbLink v-else-if="item.to" as-child>
            <RouterLink :to="item.to" class="block min-w-0"
              ><OverflowText :text="item.label" :focusable="false"
            /></RouterLink>
          </BreadcrumbLink>
          <OverflowText v-else :text="item.label" />
        </BreadcrumbItem>
      </template>
    </BreadcrumbList>
    <BreadcrumbList class="min-w-0 flex-nowrap gap-1 sm:hidden [@media(max-width:480px)]:hidden">
      <BreadcrumbItem v-if="mobileAncestors.some((item) => item.to)" class="shrink-0"
        ><BreadcrumbAncestors :items="mobileAncestors"
      /></BreadcrumbItem>
      <BreadcrumbItem v-if="parent?.to" class="min-w-0 max-w-[45%]">
        <BreadcrumbLink as-child>
          <RouterLink
            :to="parent.to"
            :aria-label="parent.label"
            class="flex min-w-0 items-center gap-0.5"
          >
            <ChevronLeft class="size-3.5 shrink-0" aria-hidden="true" /><OverflowText
              :text="parent.label"
              :focusable="false"
            />
          </RouterLink>
        </BreadcrumbLink>
      </BreadcrumbItem>
      <BreadcrumbSeparator v-if="parent" class="shrink-0" />
      <BreadcrumbItem class="min-w-0">
        <BreadcrumbPage class="block min-w-0"
          ><OverflowText :text="current.label"
        /></BreadcrumbPage>
      </BreadcrumbItem>
    </BreadcrumbList>
    <BreadcrumbList
      data-breadcrumb-layout="compact"
      class="hidden min-w-0 flex-nowrap gap-1 [@media(max-width:480px)]:flex"
    >
      <template v-if="compactAncestors.length">
        <BreadcrumbItem class="shrink-0">
          <BreadcrumbAncestors :items="compactAncestors" />
        </BreadcrumbItem>
        <BreadcrumbSeparator class="shrink-0" />
      </template>
      <BreadcrumbItem class="min-w-0 flex-1">
        <BreadcrumbPage class="block min-w-0">
          <OverflowText :text="current.label" />
        </BreadcrumbPage>
      </BreadcrumbItem>
    </BreadcrumbList>
  </Breadcrumb>
</template>
