<script setup lang="ts">
/**
 * 个人中心壳（shadcn-vue 标准组件）：
 * 左右布局，左栏资料卡随高度撑满，右栏顶部 Tabs、下面 RouterView 内容。
 * 头像在左栏，点击换头像；不重复显示页面标题。
 */
import { computed, onMounted, provide, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import {
  Bookmark,
  CalendarDays,
  Camera,
  CircleCheckBig,
  Flame,
  History,
  Home,
  Loader2,
  Lock,
  Mail,
  Monitor,
  Percent,
  Send,
  Trophy,
  User as UserIcon,
} from '@lucide/vue'

import { uploadAvatar } from '@/api/files'
import { getMyStats } from '@/api/users'
import {
  Avatar,
  AvatarFallback,
  AvatarImage,
} from '@/components/ui/avatar'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardFooter } from '@/components/ui/card'
import { Separator } from '@/components/ui/separator'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import WorkbenchShell from '@/components/common/WorkbenchShell.vue'
import { useUserStore } from '@/stores/user'
import { message } from '@/utils/feedback'
import { formatDateTime } from '@/utils/format'
import type { UserStats } from '@/types'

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
const initials = computed(() => (user.value?.nickname ?? '?').slice(0, 1).toUpperCase())

/** 个人统计由壳层统一拉取，provide 给主页复用；按用户缓存，切换 tab 重建时不再先闪空 */
let statsCache: { userId: string; data: UserStats } | null = null

function readCachedStats(userId: string): UserStats | null {
  return statsCache && statsCache.userId === userId ? statsCache.data : null
}

const stats = ref<UserStats | null>(readCachedStats(userStore.user?.id ?? ''))
provide('userStats', stats)
onMounted(async () => {
  const userId = userStore.user?.id
  if (!userId) return
  try {
    const data = await getMyStats()
    statsCache = { userId, data }
    stats.value = data
  } catch {
    // 统计接口失败时，左栏与主页热力图都降级为空态
  }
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
  { key: '/user/contests', label: t('userHome.contests'), icon: Trophy },
  { key: '/user/wrong-book', label: t('wrongBook.title'), icon: Bookmark },
  { key: '/user/profile', label: t('user.profile'), icon: UserIcon },
  { key: '/user/security', label: t('user.security'), icon: Lock },
  { key: '/user/sessions', label: t('user.sessions'), icon: Monitor },
])

function go(value: string | number): void {
  const key = String(value)
  if (route.path !== key) void router.replace(key)
}
</script>

<template>
  <RouterView v-if="isContextPage" />
  <WorkbenchShell v-else>
    <div class="grid min-h-0 flex-1 grid-cols-1 gap-6 lg:grid-cols-[260px_minmax(0,1fr)]">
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
              <Avatar class="size-16" shape="circle">
                <AvatarImage v-if="user.avatar_url" :src="user.avatar_url" :alt="user.nickname" />
                <AvatarFallback>{{ initials }}</AvatarFallback>
              </Avatar>
              <span
                class="absolute inset-0 grid place-items-center bg-black/45 text-white opacity-0 transition-opacity group-hover:opacity-100"
              >
                <Loader2 v-if="uploadingAvatar" class="size-4 animate-spin" />
                <Camera v-else class="size-4" />
              </span>
            </button>

            <div class="w-full space-y-1">
              <div class="flex items-center justify-center gap-2">
                <span class="truncate text-base font-semibold">{{ user.nickname }}</span>
                <Badge v-if="role" variant="secondary">{{ t(`user.role.${role}`) }}</Badge>
              </div>
              <p class="truncate text-sm text-muted-foreground">
                {{ user.signature || t('userHome.noSignature') }}
              </p>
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

          <CardFooter class="mt-auto flex-col items-start gap-1 py-4 text-[11.5px] text-muted-foreground">
            <p class="flex w-full items-center gap-1.5 truncate" :title="user.email">
              <Mail class="size-3.5 shrink-0" :stroke-width="1.8" />
              <span class="truncate">{{ user.email }}</span>
            </p>
            <p class="flex items-center gap-1.5">
              <CalendarDays class="size-3.5" :stroke-width="1.8" />
              {{ t('userHome.createdAt') }} · {{ formatDateTime(user.created_at) }}
            </p>
          </CardFooter>
        </Card>
      </aside>

      <section class="flex min-h-0 flex-col gap-4">
        <div class="flex justify-start">
          <Tabs :model-value="route.path" class="w-full" @update:model-value="go">
            <TabsList
              class="user-tabs h-auto w-full flex-nowrap justify-start gap-0.5 overflow-x-auto p-0.5 sm:flex-wrap sm:justify-start sm:gap-1 sm:overflow-visible sm:p-1"
            >
              <TabsTrigger
                v-for="tab in tabs"
                :key="tab.key"
                :value="tab.key"
                class="h-7 flex-none gap-1 px-2 text-[11.5px] sm:h-8 sm:gap-1.5 sm:px-3 sm:text-[12.5px]"
              >
                <component
                  :is="tab.icon"
                  class="size-3 shrink-0 sm:size-3.5"
                  :stroke-width="1.8"
                />
                {{ tab.label }}
              </TabsTrigger>
            </TabsList>
          </Tabs>
        </div>

        <div class="flex min-h-0 flex-1 flex-col overflow-y-auto pb-1">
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
<style scoped>
.user-tabs::-webkit-scrollbar {
  display: none;
}
.user-tabs {
  scrollbar-width: none;
}
</style>