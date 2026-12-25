<script setup lang="ts">
import OverflowText from '@/components/common/OverflowText.vue'
/**
 * 个人中心壳（shadcn-vue 标准组件）：
 * 左右布局，左栏资料卡随高度撑满，右栏顶部 Tabs、下面 RouterView 内容。
 * 头像在左栏，点击换头像；不重复显示页面标题。
 */
import { computed, onActivated, provide, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  Bookmark,
  Building2,
  CalendarDays,
  Camera,
  CircleCheckBig,
  FileText,
  Flame,
  History,
  Home,
  Loader2,
  Mail,
  MessagesSquare,
  Monitor,
  Percent,
  Send,
  Trophy,
  User as UserIcon,
  UserPlus,
  Users,
} from '@lucide/vue'

import { uploadAvatar } from '@/api/files'
import { getMyStats, getUserPublicProfile } from '@/api/users'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import BaseAvatar from '@/components/common/BaseAvatar.vue'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { UserPublicProfile, UserStats } from '@/types'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const user = computed(() => userStore.user)
const isContextPage = computed(() => route.meta.contextPage === true)
const role = computed(() => {
  const roles = user.value?.roles ?? []
  if (roles.includes('admin')) return 'admin'
  if (roles.includes('user')) return 'user'
  return null
})

type FollowCounts = Pick<UserPublicProfile, 'followers_count' | 'following_count'>

/** 个人统计由壳层统一拉取，provide 给主页复用；按用户缓存，切换 tab 重建时不再先闪空 */
let statsCache: { userId: string; data: UserStats } | null = null
let followsCache: { userId: string; data: FollowCounts } | null = null

function readCachedStats(userId: string): UserStats | null {
  return statsCache && statsCache.userId === userId ? statsCache.data : null
}

function readCachedFollows(userId: string): FollowCounts | null {
  return followsCache && followsCache.userId === userId ? followsCache.data : null
}

const stats = ref<UserStats | null>(readCachedStats(userStore.user?.id ?? ''))
const follows = ref<FollowCounts | null>(readCachedFollows(userStore.user?.id ?? ''))
const statsLoading = ref(!stats.value)
provide('userStats', stats)
provide('userStatsLoading', statsLoading)
let statsRequest = 0
async function refreshStats() {
  const request = ++statsRequest
  const userId = userStore.user?.id
  if (!userId) return
  statsLoading.value = true
  try {
    const data = await getMyStats()
    if (request !== statsRequest || userId !== userStore.user?.id) return
    statsCache = { userId, data }
    stats.value = data
  } catch {
    // 首次拉取失败不伪造零值；后台刷新失败保留已经加载的数据。
  } finally {
    if (request === statsRequest && userId === userStore.user?.id) statsLoading.value = false
  }
}
provide('refreshStats', refreshStats)
watch(isContextPage, (fullScreen) => {
  if (!fullScreen) void refreshStats()
})

async function loadFollowCounts(): Promise<void> {
  const userId = userStore.user?.id
  if (!userId) return
  try {
    const profile = await getUserPublicProfile(userId)
    const data = {
      followers_count: profile.followers_count,
      following_count: profile.following_count,
    }
    followsCache = { userId, data }
    follows.value = data
  } catch {
    follows.value = readCachedFollows(userId)
  }
}

provide('refreshFollowCounts', loadFollowCounts)
onActivated(() => {
  void refreshStats()
  void loadFollowCounts()
})

const miniStats = computed(() => {
  const summary = stats.value?.summary
  return [
    {
      key: 'solved',
      label: t('userStats.solved'),
      value: summary ? String(summary.solved_problems) : '—',
      icon: CircleCheckBig,
    },
    {
      key: 'submissions',
      label: t('userStats.submissions'),
      value: summary ? String(summary.total_submissions) : '—',
      icon: Send,
    },
    {
      key: 'passRate',
      label: t('userStats.passRate'),
      value: summary ? `${summary.pass_rate}%` : '—',
      icon: Percent,
    },
    {
      key: 'activeDays',
      label: t('userStats.activeDays'),
      value: summary ? String(summary.active_days) : '—',
      icon: Flame,
    },
    {
      key: 'bookmarks',
      label: t('userStats.bookmarks'),
      value: summary ? String(summary.bookmark_count) : '—',
      icon: Bookmark,
    },
    {
      key: 'contests',
      label: t('userStats.contests'),
      value: summary ? String(summary.contest_count) : '—',
      icon: Trophy,
    },
    {
      key: 'following',
      label: t('userProfile.following'),
      value: follows.value ? String(follows.value.following_count) : '—',
      icon: UserPlus,
    },
    {
      key: 'followers',
      label: t('userProfile.followers'),
      value: follows.value ? String(follows.value.followers_count) : '—',
      icon: Users,
    },
  ]
})

const avatarInput = ref<HTMLInputElement>()
const uploadingAvatar = ref(false)

async function onAvatarChosen(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  const allowed = ['image/jpeg', 'image/png', 'image/webp', 'image/gif']
  if (!allowed.includes(file.type) || file.size > 2 * 1024 * 1024) {
    message.warning(t('profile.invalidAvatar'))
    return
  }
  uploadingAvatar.value = true
  try {
    const result = await uploadAvatar(file)
    await userStore.updateProfile({ avatar_url: result.url })
    message.success(t('profile.uploadSuccess'))
  } catch (error) {
    message.error(error instanceof Error ? error.message : t('profile.uploadFailed'))
  } finally {
    uploadingAvatar.value = false
  }
}

const tabs = computed(() => [
  { key: '/user', label: t('user.home'), icon: Home },
  { key: '/user/submissions', label: t('userStats.recentSubmissions'), icon: History },
  { key: '/user/solutions', label: t('userProfile.mySolutions'), icon: FileText },
  { key: '/user/posts', label: t('userProfile.myPosts'), icon: MessagesSquare },
  { key: '/user/contests', label: t('userHome.contests'), icon: Trophy },
  { key: '/user/social', label: t('user.social'), icon: Users },
  { key: '/user/wrong-book', label: t('wrongBook.title'), icon: Bookmark },
  { key: '/user/profile', label: t('user.account'), icon: UserIcon },
  { key: '/user/sessions', label: t('user.sessions'), icon: Monitor },
])

const tabViewport = ref<HTMLElement | null>(null)

function revealTab(tab: HTMLElement | null): void {
  const viewport = tabViewport.value
  if (!viewport || !tab) return

  const frame = viewport.getBoundingClientRect()
  const item = tab.getBoundingClientRect()
  if (item.left < frame.left) viewport.scrollBy({ left: item.left - frame.left - 4 })
  else if (item.right > frame.right) viewport.scrollBy({ left: item.right - frame.right + 4 })
}

function onTabFocus(event: FocusEvent): void {
  if (event.target instanceof HTMLElement) revealTab(event.target.closest('[role="tab"]'))
}

watch([() => route.path, tabViewport], () => {
  revealTab(tabViewport.value?.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]') ?? null)
}, { flush: 'post' })

function go(value: string | number): void {
  const key = String(value)
  if (route.path !== key) void router.replace(key)
}
</script>

<template>
  <RouterView v-if="isContextPage" :key="route.path" />
  <WorkbenchShell v-else>
    <div class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside class="min-h-0">
        <Card v-if="user" class="flex h-full flex-col">
          <CardContent class="flex flex-col items-center gap-3 pt-6 text-center">
            <button
              type="button"
              class="group relative shrink-0 overflow-hidden rounded-full"
              :disabled="uploadingAvatar"
              :aria-label="t('action.change')"
              @click="avatarInput?.click()"
            >
              <BaseAvatar :src="user.avatar_url" :name="user.nickname" :size="64" />
              <span
                class="absolute inset-0 grid place-items-center bg-black/45 text-white opacity-0 transition-opacity group-hover:opacity-100"
              >
                <Loader2 v-if="uploadingAvatar" class="size-4 animate-spin" />
                <Camera v-else class="size-4" />
              </span>
            </button>

            <div class="w-full space-y-1">
              <div class="flex items-center justify-center gap-2">
                <OverflowText class="truncate text-base font-semibold" :text="user.nickname" />
                <Badge v-if="role" variant="secondary">{{ t(`user.role.${role}`) }}</Badge>
              </div>
              <p class="text-sm text-muted-foreground"><OverflowText :text="user.signature || t('userHome.noSignature')" /></p>
            </div>
          </CardContent>

          <Separator />

          <CardContent class="flex-1 py-4">
            <dl class="space-y-1">
              <div
                v-for="item in miniStats"
                :key="item.key"
                class="flex items-center justify-between rounded-md px-2 py-1.5 text-[12.5px] transition-colors hover:bg-muted/50"
              >
                <dt class="flex items-center gap-2 text-muted-foreground">
                  <component :is="item.icon" class="size-3.5" :stroke-width="1.8" />
                  {{ item.label }}
                </dt>
                <dd class="font-semibold tabular-nums">{{ item.value }}</dd>
              </div>
            </dl>
          </CardContent>

          <Separator />

          <CardFooter
            class="mt-auto flex-col items-start gap-1 py-4 text-[11.5px] text-muted-foreground"
          >
            <p class="flex w-full min-w-0 items-center gap-1.5">
              <Mail class="size-3.5 shrink-0" :stroke-width="1.8" />
              <OverflowText class="truncate" :text="user.email" />
            </p>
            <p v-if="user.affiliation" class="flex w-full items-start gap-1.5">
              <Building2 class="mt-px size-3.5 shrink-0" :stroke-width="1.8" aria-hidden="true" />
              <span class="sr-only">{{ t('profile.affiliation') }}：</span>
              <span class="min-w-0 [overflow-wrap:anywhere]">{{ user.affiliation }}</span>
            </p>
            <p class="flex items-center gap-1.5">
              <CalendarDays class="size-3.5" :stroke-width="1.8" />
              {{ t('userHome.createdAt') }} · {{ formatDateTime(user.created_at) }}
            </p>
          </CardFooter>
        </Card>
      </aside>

      <section class="flex min-h-0 min-w-0 flex-col gap-4">
        <div
          ref="tabViewport"
          class="w-full min-w-0 overflow-x-auto overscroll-x-contain scroll-smooth [scrollbar-width:none] motion-reduce:scroll-auto [&::-webkit-scrollbar]:hidden"
          @focusin="onTabFocus"
        >
          <Tabs :model-value="route.path" class="w-max min-w-full" @update:model-value="go">
            <TabsList
              :aria-label="t('nav.userCenter')"
              class="h-auto w-full flex-nowrap justify-start gap-0.5 p-0.5 sm:gap-1 sm:p-1"
            >
              <TabsTrigger
                v-for="tab in tabs"
                :key="tab.key"
                :value="tab.key"
                class="h-7 flex-none gap-1 px-2 text-[11.5px] sm:h-8 sm:gap-1.5 sm:px-3 sm:text-[12.5px]"
              >
                <component :is="tab.icon" class="size-3 shrink-0 sm:size-3.5" :stroke-width="1.8" />
                {{ tab.label }}
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>

        <div class="scrollbar-none flex min-h-0 flex-1 flex-col overflow-y-auto pb-1">
          <RouterView />
        </div>
      </section>
    </div>

    <input
      ref="avatarInput"
      type="file"
      accept="image/jpeg,image/png,image/webp,image/gif"
      class="hidden"
      @change="onAvatarChosen"
    />
  </WorkbenchShell>
</template>
