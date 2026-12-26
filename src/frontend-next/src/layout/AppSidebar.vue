<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
import { computed, useTemplateRef } from 'vue'
import { useSwipe } from '@vueuse/core'
import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  ArrowLeft,
  Building2,
  ChevronsUpDown,
  LayoutDashboard,
  LogOut,
  X,
  UserRound,
} from '@lucide/vue'

import BrandMark from '@/layout/BrandMark.vue'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Separator } from '@/components/ui/separator'
import { SheetClose, SheetFooter, SheetHeader } from '@/components/ui/sheet'
import { ScrollArea } from '@/components/ui/scroll-area'
import { TooltipHint } from '@/components/ui/tooltip'
import { useRouteIntentPrefetch } from '@/router/prefetch'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'

export interface NavItem {
  key: string
  to?: string
  label: string
  icon?: unknown
  badge?: string | number
}

export interface NavGroup {
  label?: string
  items: NavItem[]
}

const props = defineProps<{
  area: 'front' | 'admin' | 'user'
  groups: NavGroup[]
  active: string
}>()

const emit = defineEmits<{
  select: [key: string]
  close: []
  back: []
}>()

const router = useRouter()
const prefetch = useRouteIntentPrefetch(router)
const { t } = useI18n()
const appStore = useAppStore()
const userStore = useUserStore()

const subtitle = computed(() => {
  if (props.area === 'admin') return t('nav.admin')
  if (props.area === 'user') return t('nav.userCenter')
  return t('app.tagline')
})
const isStaff = computed(() => userStore.isAdmin)

const sidebar = useTemplateRef<HTMLElement>('sidebar')
useSwipe(sidebar, {
  onSwipeEnd(event, direction) {
    if (event.type === 'touchend' && direction === 'left') emit('close')
  },
})

function go(path: string): void {
  emit('close')
  void router.push(path)
}

async function logout(): Promise<void> {
  emit('close')
  await userStore.logout()
  void router.replace('/login')
}
</script>

<template>
  <div ref="sidebar" class="flex h-full min-h-0 touch-pan-y touch-pinch-zoom flex-col">
    <SheetHeader class="shrink-0 p-3">
      <div class="flex items-center gap-2">
        <RouterLink
          to="/"
          class="flex min-w-0 flex-1 items-center gap-2 rounded-md p-1 hover:bg-sidebar-accent"
          @click="emit('close')"
        >
          <BrandMark size="sm" />
          <span class="min-w-0 flex-1 text-left leading-tight">
            <OverflowText
              class="block truncate text-sm font-semibold"
              :text="appStore.siteName"
              :focusable="false"
            />
            <OverflowText
              class="block truncate text-xs text-muted-foreground"
              :text="subtitle"
              :focusable="false"
            />
          </span>
        </RouterLink>
        <TooltipHint :text="t('app.closeNav')" side="bottom">
          <SheetClose as-child>
            <Button type="button" variant="ghost" size="icon-sm" :aria-label="t('app.closeNav')">
              <X />
            </Button>
          </SheetClose>
        </TooltipHint>
      </div>
    </SheetHeader>

    <ScrollArea class="min-h-0 flex-1">
      <nav class="flex flex-col gap-2 p-2 pt-0" :aria-label="t('app.navTitle')">
        <section v-for="group in groups" :key="group.label ?? area" class="flex flex-col gap-1">
          <h2
            v-if="group.label"
            class="flex h-8 items-center px-2 text-xs font-medium text-sidebar-foreground/70"
          >
            {{ group.label }}
          </h2>
          <Button
            v-for="item in group.items"
            :key="item.key"
            variant="ghost"
            type="button"
            class="w-full justify-start gap-2 px-2 font-normal hover:bg-sidebar-accent hover:text-sidebar-accent-foreground aria-[current=page]:bg-sidebar-accent aria-[current=page]:font-medium aria-[current=page]:text-sidebar-accent-foreground"
            :aria-current="active === item.key ? 'page' : undefined"
            @pointerenter="area === 'front' && item.to && prefetch.hover(item.to, $event)"
            @pointerleave="prefetch.cancel()"
            @focus="area === 'front' && item.to && prefetch.focus(item.to, $event)"
            @click="emit('select', item.key)"
          >
            <component :is="item.icon" v-if="item.icon" />
            <OverflowText
              class="min-w-0 flex-1 truncate text-left"
              :text="item.label"
              :focusable="false"
            />
            <span v-if="item.badge" class="text-xs tabular-nums">{{ item.badge }}</span>
          </Button>
        </section>
      </nav>
    </ScrollArea>

    <Separator class="bg-sidebar-border" />
    <SheetFooter class="shrink-0 p-2">
      <Button v-if="area !== 'front'" variant="ghost" class="justify-start" @click="emit('back')">
        <ArrowLeft />
        {{ t('admin.backToApp') }}
      </Button>
      <DropdownMenu v-if="userStore.user">
        <DropdownMenuTrigger as-child>
          <Button
            variant="ghost"
            type="button"
            class="h-auto w-full justify-start gap-2 p-2 text-left hover:bg-sidebar-accent data-[state=open]:bg-sidebar-accent"
            :aria-label="t('app.accountMenu')"
          >
            <BaseAvatar
              :src="userStore.user.avatar_url"
              :name="userStore.user.nickname"
              :size="32"
            />
            <span class="min-w-0 flex-1">
              <OverflowText
                class="block truncate text-sm font-medium leading-5"
                :text="userStore.user.nickname"
                :focusable="false"
              />
              <OverflowText
                class="block truncate text-xs font-normal text-muted-foreground"
                :text="userStore.user.email"
                :focusable="false"
              />
            </span>
            <ChevronsUpDown class="size-4 shrink-0 text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          side="top"
          align="start"
          class="w-(--reka-dropdown-menu-trigger-width)"
        >
          <DropdownMenuItem class="cursor-pointer text-[13px]" @select="go('/user')">
            <UserRound class="mr-2 size-4" />
            {{ t('user.home') }}
          </DropdownMenuItem>
          <DropdownMenuItem class="cursor-pointer text-[13px]" @select="go('/orgs/mine')">
            <Building2 class="mr-2 size-4" />
            {{ t('nav.orgs') }}
          </DropdownMenuItem>
          <DropdownMenuItem
            v-if="area !== 'admin' && isStaff"
            class="cursor-pointer text-[13px]"
            @select="go('/admin/problems')"
          >
            <LayoutDashboard class="mr-2 size-4" />
            {{ t('nav.admin') }}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem class="cursor-pointer text-[13px]" @select="logout">
            <LogOut class="mr-2 size-4" />
            {{ t('user.logout') }}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <div v-else class="grid grid-cols-2 gap-2">
        <Button variant="outline" size="toolbar" @click="go('/login')">
          {{ t('user.login') }}
        </Button>
        <Button size="toolbar" @click="go('/register')">
          {{ t('user.register') }}
        </Button>
      </div>
    </SheetFooter>
  </div>
</template>
