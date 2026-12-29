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
  LogIn,
  UserRoundPlus,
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
  compact?: boolean
  rail?: boolean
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
    if (!props.rail && !props.compact && event.type === 'touchend' && direction === 'left')
      emit('close')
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
  <div ref="sidebar" class="flex h-full w-full min-h-0 touch-pan-y touch-pinch-zoom flex-col">
    <SheetHeader
      v-if="rail"
      class="h-14 shrink-0 justify-center border-b border-sidebar-border p-0"
    >
      <RouterLink
        to="/"
        class="flex h-full min-w-0 items-center gap-2 px-3"
        :aria-label="appStore.siteName"
      >
        <BrandMark size="sm" />
        <span
          class="min-w-0 flex-1 overflow-hidden whitespace-nowrap text-left leading-tight transition-opacity duration-150 motion-reduce:transition-none"
          :class="compact ? 'opacity-0' : 'opacity-100'"
          :aria-hidden="compact"
        >
          <span class="block truncate text-sm font-semibold">{{ appStore.siteName }}</span>
          <span class="block truncate text-xs text-muted-foreground">{{ subtitle }}</span>
        </span>
      </RouterLink>
    </SheetHeader>
    <SheetHeader v-else class="shrink-0 p-3">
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

    <component
      :is="rail ? 'div' : ScrollArea"
      class="min-h-0 flex-1"
      :class="rail ? 'overflow-x-hidden overflow-y-auto scrollbar-none overscroll-contain' : ''"
      :data-rail-scroll="rail ? '' : undefined"
    >
      <nav
        class="flex flex-col gap-2 p-2"
        :class="rail ? 'pt-2' : 'pt-0'"
        :aria-label="t('app.navTitle')"
      >
        <section v-for="group in groups" :key="group.label ?? area" class="flex flex-col gap-1">
          <h2
            v-if="group.label"
            class="relative flex h-8 shrink-0 items-center overflow-hidden px-2 text-xs font-medium text-sidebar-foreground/70"
          >
            <span
              class="whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none"
              :class="compact ? 'opacity-0' : 'opacity-100'"
              :aria-hidden="compact"
              >{{ group.label }}</span
            >
            <Separator
              v-if="rail"
              class="absolute left-2 top-1/2 w-6 bg-sidebar-border transition-opacity duration-150 motion-reduce:transition-none"
              :class="compact ? 'opacity-100' : 'opacity-0'"
            />
          </h2>
          <TooltipHint
            v-for="item in group.items"
            :key="item.key"
            :text="item.label"
            side="right"
            :disabled="!compact"
            :stable="rail"
          >
            <Button
              variant="ghost"
              type="button"
              class="font-normal hover:bg-sidebar-accent hover:text-sidebar-accent-foreground aria-[current=page]:bg-sidebar-accent aria-[current=page]:font-medium aria-[current=page]:text-sidebar-accent-foreground"
              :class="
                rail
                  ? 'h-9 w-full min-w-0 shrink-0 justify-start gap-0 overflow-hidden px-3'
                  : 'w-full justify-start gap-2 px-2'
              "
              :aria-label="rail ? item.label : undefined"
              :aria-current="active === item.key ? 'page' : undefined"
              @pointerenter="area === 'front' && item.to && prefetch.hover(item.to, $event)"
              @pointerleave="prefetch.cancel()"
              @focus="area === 'front' && item.to && prefetch.focus(item.to, $event)"
              @click="emit('select', item.key)"
            >
              <component :is="item.icon" v-if="item.icon" />
              <OverflowText
                class="min-w-0 flex-1 truncate whitespace-nowrap text-left transition-opacity duration-150 motion-reduce:transition-none"
                :class="rail ? (compact ? 'ml-3 opacity-0' : 'ml-3 opacity-100') : ''"
                :aria-hidden="compact"
                :text="item.label"
                :focusable="false"
              />
              <span v-if="item.badge && !compact" class="text-xs tabular-nums">{{
                item.badge
              }}</span>
            </Button>
          </TooltipHint>
        </section>
      </nav>
    </component>

    <Separator class="bg-sidebar-border" />
    <SheetFooter class="shrink-0 p-2">
      <TooltipHint
        v-if="area !== 'front'"
        :text="t('admin.backToApp')"
        side="right"
        :disabled="!compact"
        :stable="rail"
      >
        <Button
          variant="ghost"
          :class="rail ? 'h-9 w-full justify-start gap-0 overflow-hidden px-3' : 'justify-start'"
          :aria-label="t('admin.backToApp')"
          @click="emit('back')"
        >
          <ArrowLeft />
          <span
            class="min-w-0 overflow-hidden whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none"
            :class="rail ? (compact ? 'ml-3 opacity-0' : 'ml-3 opacity-100') : ''"
            :aria-hidden="compact"
            >{{ t('admin.backToApp') }}</span
          >
        </Button>
      </TooltipHint>
      <DropdownMenu v-if="userStore.user">
        <DropdownMenuTrigger as-child>
          <Button
            variant="ghost"
            type="button"
            class="hover:bg-sidebar-accent data-[state=open]:bg-sidebar-accent"
            :class="
              rail
                ? 'h-12 w-full justify-start gap-0 overflow-hidden px-1 text-left'
                : 'h-auto w-full justify-start gap-2 p-2 text-left'
            "
            :aria-label="t('app.accountMenu')"
          >
            <BaseAvatar
              :src="userStore.user.avatar_url"
              :name="userStore.user.nickname"
              :size="32"
            />
            <span
              class="min-w-0 flex-1 overflow-hidden whitespace-nowrap transition-opacity duration-150 motion-reduce:transition-none"
              :class="rail ? (compact ? 'ml-3 opacity-0' : 'ml-3 opacity-100') : ''"
              :aria-hidden="compact"
            >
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
            <ChevronsUpDown v-if="!compact" class="size-4 shrink-0 text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          :side="compact ? 'right' : 'top'"
          :align="compact ? 'end' : 'start'"
          :class="compact ? 'min-w-44' : 'w-(--reka-dropdown-menu-trigger-width)'"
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

      <div v-else-if="rail" class="flex flex-col gap-1">
        <TooltipHint :text="t('user.login')" side="right" :disabled="!compact" stable>
          <Button
            variant="ghost"
            class="h-9 w-full justify-start gap-0 overflow-hidden px-3"
            :aria-label="t('user.login')"
            @click="go('/login')"
            ><LogIn /><span
              class="ml-3 min-w-0 whitespace-nowrap transition-opacity duration-150"
              :class="compact ? 'opacity-0' : 'opacity-100'"
              :aria-hidden="compact"
              >{{ t('user.login') }}</span
            ></Button
          >
        </TooltipHint>
        <TooltipHint :text="t('user.register')" side="right" :disabled="!compact" stable>
          <Button
            variant="ghost"
            class="h-9 w-full justify-start gap-0 overflow-hidden px-3"
            :aria-label="t('user.register')"
            @click="go('/register')"
            ><UserRoundPlus /><span
              class="ml-3 min-w-0 whitespace-nowrap transition-opacity duration-150"
              :class="compact ? 'opacity-0' : 'opacity-100'"
              :aria-hidden="compact"
              >{{ t('user.register') }}</span
            ></Button
          >
        </TooltipHint>
      </div>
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
