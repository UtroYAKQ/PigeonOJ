<script setup lang="ts">
import { activeMenu } from '@/router/contextNavigation'
import { computed, onScopeDispose, ref, watch, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useEventListener, useMediaQuery } from '@vueuse/core'
import { PanelLeft, Search } from '@lucide/vue'

import AppSidebar, { type NavGroup, type NavItem } from '@/layout/AppSidebar.vue'
import { Button } from '@/components/ui/button'
import { Separator } from '@/components/ui/separator'
import AppBreadcrumb from '@/layout/AppBreadcrumb.vue'
import { buildNavigationCrumbs } from '@/router/navigationCrumbs'
import { provideNavigationCrumbTitles } from '@/router/navigationCrumbTitles'
import {
  applyRouteDocumentTitle,
  registerDocumentTitleResolver,
  resolveEntityDocumentTitle,
} from '@/router/documentTitle'
import CommandPalette, { type CommandItem } from '@/layout/CommandPalette.vue'
import LocaleMenu from '@/layout/LocaleMenu.vue'
import InboxLink from '@/views/inbox/InboxLink.vue'
import ThemeToggle from '@/layout/ThemeToggle.vue'
import { resolveIcon } from '@/layout/icons'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
  SheetTrigger,
} from '@/components/ui/sheet'
import { TooltipHint } from '@/components/ui/tooltip'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const appStore = useAppStore()
const userStore = useUserStore()

const navOpen = ref(false)
const isDesktop = useMediaQuery('(min-width: 1024px)')
const desktopOpen = ref(false)
const desktopExpanded = computed(() => isDesktop.value && desktopOpen.value)
watch(isDesktop, () => {
  navOpen.value = false
})
const commandOpen = ref(false)
const scroller = ref<HTMLElement | null>(null)

const isAdminArea = computed(() => route.path.startsWith('/admin'))

const isStaff = computed(() => userStore.isAdmin)

const frontGroups = computed<NavGroup[]>(() => [
  {
    items: [
      { key: '/', to: '/', label: t('nav.home'), icon: resolveIcon('HomeFilled') },
      {
        key: '/problems',
        to: '/problems/list',
        label: t('nav.problems'),
        icon: resolveIcon('Collection'),
      },
      {
        key: '/problem-sets',
        to: '/problem-sets/list',
        label: t('nav.problemSets'),
        icon: resolveIcon('Document'),
      },
      {
        key: '/contests',
        to: '/contests/list',
        label: t('nav.contests'),
        icon: resolveIcon('Trophy'),
      },
      // 组织入口只在左下角账户菜单（/orgs/mine），不进侧栏与命令面板
      { key: '/teams', to: '/teams/mine', label: t('nav.teams'), icon: resolveIcon('UserFilled') },
      { key: '/plaza', to: '/plaza', label: t('nav.plaza'), icon: resolveIcon('Plaza') },
    ],
  },
])

const adminGroups = computed<NavGroup[]>(() => {
  const groups: NavGroup[] = [
    {
      label: t('app.groupContent'),
      items: [
        { key: '/admin/problems', label: t('nav.problemsManage'), icon: resolveIcon('Collection') },
        {
          key: '/admin/problem-sets',
          label: t('nav.problemSetsManage'),
          icon: resolveIcon('Document'),
        },
        { key: '/admin/contests', label: t('nav.contestsManage'), icon: resolveIcon('Trophy') },
        {
          key: '/admin/virtual-sessions',
          label: t('contests.virtual.title'),
          icon: resolveIcon('Timer'),
        },
        {
          key: '/admin/homeworks',
          label: t('nav.homeworksManage'),
          icon: resolveIcon('ListChecks'),
        },
        { key: '/admin/tags', label: t('nav.tags'), icon: resolveIcon('PriceTag') },
      ],
    },
  ]
  if (userStore.isAdmin) {
    groups.push({
      label: t('app.groupCommunity'),
      items: [
        { key: '/admin/users', label: t('nav.users'), icon: resolveIcon('User') },
        { key: '/admin/teams', label: t('nav.teamsManage'), icon: resolveIcon('UserFilled') },
        { key: '/admin/orgs', label: t('nav.orgsManage'), icon: resolveIcon('OfficeBuilding') },
        { key: '/admin/announcements', label: t('inbox.system'), icon: resolveIcon('Megaphone') },
        { key: '/admin/reports', label: t('nav.reports'), icon: resolveIcon('Warning') },
        { key: '/admin/solutions', label: t('nav.solutionsManage'), icon: resolveIcon('Document') },
        { key: '/admin/plaza', label: t('nav.plazaManage'), icon: resolveIcon('Plaza') },
      ],
    })
    groups.push({
      label: t('app.groupData'),
      items: [
        {
          key: '/admin/submissions',
          label: t('nav.submissionsManage'),
          icon: resolveIcon('Document'),
        },
        { key: '/admin/resources', label: t('nav.resources'), icon: resolveIcon('HardDrive') },
        { key: '/admin/logs', label: t('nav.logs'), icon: resolveIcon('Document') },
        { key: '/admin/online', label: t('nav.onlineUsers'), icon: resolveIcon('Aim') },
      ],
    })
    groups.push({
      label: t('app.groupSystem'),
      items: [
        { key: '/admin/home', label: t('nav.homeConfig'), icon: resolveIcon('Picture') },
        { key: '/admin/configs', label: t('nav.configs'), icon: resolveIcon('Setting') },
        { key: '/admin/server-status', label: t('nav.serverStatus'), icon: resolveIcon('Server') },
        { key: '/admin/sandbox', label: t('nav.sandbox'), icon: resolveIcon('Odometer') },
      ],
    })
  }
  return groups
})

const sidebarGroups = computed(() => (isAdminArea.value ? adminGroups.value : frontGroups.value))
const allNavItems = computed<NavItem[]>(() =>
  [...frontGroups.value, ...adminGroups.value].flatMap((group) => group.items),
)

const activeKey = computed(() =>
  activeMenu(
    route,
    allNavItems.value.map((item) => item.key),
  ),
)

const commandItems = computed<CommandItem[]>(() => {
  const items: CommandItem[] = allNavItems.value.map((item) => ({
    key: item.key,
    label: item.label,
    group: isStaff.value ? t('app.groupNav') : t('app.groupPages'),
    icon: item.icon,
    run: () => router.push(item.to ?? item.key),
  }))
  if (userStore.isLoggedIn) {
    items.push({
      key: '/user',
      label: t('user.home'),
      group: t('app.groupAccount'),
      icon: resolveIcon('User'),
      run: () => router.push('/user'),
    })
  }
  return items
})

const shortcutKey = computed(() =>
  typeof navigator !== 'undefined' && navigator.userAgent.includes('Mac') ? '⌘' : 'Ctrl',
)

const cacheScope = computed(() => userStore.user?.id ?? 'anon')
const crumbTitles = provideNavigationCrumbTitles(() => cacheScope.value)
onScopeDispose(
  registerDocumentTitleResolver((target) =>
    target.fullPath === route.fullPath
      ? resolveEntityDocumentTitle(target, crumbTitles)
      : undefined,
  ),
)
watchEffect(() => applyRouteDocumentTitle(route, appStore.siteName, t))
const breadcrumbs = computed(() => buildNavigationCrumbs(route, t, (key) => crumbTitles.get(key)))

/** 个人中心所有子路由共用同一个外层壳实例，避免切 tab 时重建导致左栏数据闪空 */
const isUserRoute = computed(() => route.path === '/user' || route.path.startsWith('/user/'))
const viewKey = computed(() => (isUserRoute.value ? '/user' : route.path))
const viewKeepAlive = computed(() => isUserRoute.value)

useEventListener(window, 'keydown', (event: KeyboardEvent) => {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    if (event.repeat) return
    if (commandOpen.value) commandOpen.value = false
    else openSearch()
  }
})

function openSearch(): void {
  navOpen.value = false
  commandOpen.value = true
}

function selectNav(key: string): void {
  navOpen.value = false
  const item = allNavItems.value.find((candidate) => candidate.key === key)
  void router.push(item?.to ?? key)
}

function backToWorkspace(): void {
  navOpen.value = false
  router.push('/')
}

watch(
  () => route.fullPath,
  () => {
    navOpen.value = false
    scroller.value?.scrollTo({ top: 0 })
  },
)
</script>

<template>
  <div class="flex h-dvh w-full overflow-hidden bg-background text-foreground">
    <aside
      id="desktop-navigation"
      data-icon-rail
      :data-expanded="desktopExpanded"
      class="hidden shrink-0 overflow-hidden border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width] duration-200 ease-in-out motion-reduce:transition-none lg:flex"
      :class="desktopExpanded ? 'w-64' : 'w-14'"
      :aria-label="t('app.navTitle')"
    >
      <AppSidebar
        rail
        :compact="!desktopExpanded"
        :area="isAdminArea ? 'admin' : 'front'"
        :groups="sidebarGroups"
        :active="activeKey"
        @select="selectNav"
        @back="backToWorkspace"
      />
    </aside>
    <div class="flex min-h-0 min-w-0 flex-1 flex-col">
      <header class="flex h-14 shrink-0 items-center gap-2 border-b border-border/70 px-3 sm:px-4">
        <div v-if="isDesktop">
          <TooltipHint :text="t(desktopExpanded ? 'app.closeNav' : 'app.expandRail')" side="bottom">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              :aria-label="t(desktopExpanded ? 'app.closeNav' : 'app.expandRail')"
              :aria-expanded="desktopExpanded"
              aria-controls="desktop-navigation"
              @click="desktopOpen = !desktopOpen"
            >
              <PanelLeft />
            </Button>
          </TooltipHint>
        </div>
        <Sheet v-else v-model:open="navOpen">
          <TooltipHint :text="t('app.expandRail')" side="bottom">
            <SheetTrigger as-child>
              <Button type="button" variant="ghost" size="icon" :aria-label="t('app.expandRail')">
                <PanelLeft />
              </Button>
            </SheetTrigger>
          </TooltipHint>
          <SheetContent
            side="left"
            :show-close-button="false"
            class="max-w-[86vw] gap-0 border-sidebar-border bg-sidebar p-0 text-sidebar-foreground data-[side=left]:w-72 data-[side=left]:sm:max-w-64 data-open:slide-in-from-left! data-closed:slide-out-to-left!"
            @close-auto-focus="commandOpen && $event.preventDefault()"
          >
            <SheetTitle class="sr-only">{{ t('app.navTitle') }}</SheetTitle>
            <SheetDescription class="sr-only">{{ t('app.navDesc') }}</SheetDescription>
            <AppSidebar
              :area="isAdminArea ? 'admin' : 'front'"
              :groups="sidebarGroups"
              :active="activeKey"
              @select="selectNav"
              @close="navOpen = false"
              @back="backToWorkspace"
            />
          </SheetContent>
        </Sheet>

        <Separator v-if="breadcrumbs.length" orientation="vertical" class="mr-2 h-4" />
        <AppBreadcrumb :items="breadcrumbs" />

        <div class="ml-auto flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            class="hidden h-8 w-[224px] items-center gap-2 rounded-md border border-border bg-background px-2.5 text-[13px] text-muted-foreground transition-colors hover:bg-muted/50 xl:flex"
            @click="openSearch"
          >
            <Search class="size-3.5 shrink-0" />
            <span class="flex-1 text-left">{{ t('app.searchMenu') }}</span>
            <span class="flex items-center gap-1">
              <span
                class="rounded border border-border bg-muted px-1 py-0.5 text-[9px] leading-none"
              >
                {{ shortcutKey }}
              </span>
              <span
                class="rounded border border-border bg-muted px-1 py-0.5 text-[9px] leading-none"
                >K</span
              >
            </span>
          </button>

          <button
            type="button"
            class="grid size-8 place-items-center rounded-md border border-border bg-background text-muted-foreground transition-colors hover:bg-muted hover:text-foreground xl:hidden"
            :aria-label="t('app.searchMenu')"
            @click="openSearch"
          >
            <Search class="size-3.5" />
          </button>

          <TooltipHint v-if="!isAdminArea" text="GitHub" side="bottom">
            <Button
              as="a"
              href="https://github.com/UtroYAKQ/PigeonOJ"
              target="_blank"
              rel="noopener noreferrer"
              variant="ghost"
              size="icon-sm"
              aria-label="GitHub"
            >
              <svg viewBox="0 0 16 16" fill="currentColor" class="size-4" aria-hidden="true">
                <path d="M8 0a8 8 0 0 0-2.53 15.59c.4.07.55-.17.55-.38l-.01-1.49c-2.23.48-2.7-.95-2.7-.95-.36-.92-.89-1.16-.89-1.16-.73-.5.06-.49.06-.49.81.06 1.23.83 1.23.83.71 1.22 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.58.82-2.14-.08-.2-.36-1.01.08-2.11 0 0 .67-.21 2.2.82A7.6 7.6 0 0 1 8 3.91c.68 0 1.36.09 2 .27 1.53-1.03 2.2-.82 2.2-.82.44 1.1.16 1.91.08 2.11.51.56.82 1.27.82 2.14 0 3.07-1.87 3.74-3.65 3.94.29.25.54.73.54 1.48l-.01 2.18c0 .21.15.46.55.38A8 8 0 0 0 8 0Z" />
              </svg>
            </Button>
          </TooltipHint>
          <LocaleMenu />
          <ThemeToggle />
          <InboxLink v-if="userStore.user" :key="userStore.user.id" />
        </div>
      </header>

      <main ref="scroller" class="min-h-0 flex-1 overscroll-contain overflow-y-auto">
        <router-view v-slot="{ Component }" :key="cacheScope">
          <keep-alive :max="8">
            <component :is="Component" v-if="viewKeepAlive" :key="viewKey" />
          </keep-alive>
          <component :is="Component" v-if="!viewKeepAlive" :key="viewKey" />
        </router-view>
      </main>

      <footer
        v-if="appStore.siteConfig.icp"
        class="shrink-0 border-t border-border/70 py-1.5 text-center text-[12px] text-muted-foreground"
      >
        {{ appStore.siteConfig.icp }}
      </footer>
    </div>

    <CommandPalette v-model:open="commandOpen" :items="commandItems" />
  </div>
</template>
