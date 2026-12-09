<script setup lang="ts">
/**
 * 个人中心「社交」tab（/user/social）：
 * 我的关注 / 我的粉丝切换 + 查找用户关注；列表复用 FollowUserList。
 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { UserPlus } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useUserStore } from '@/stores/user'
import FollowUserList from './components/FollowUserList.vue'
import UserSearchDialog from './components/UserSearchDialog.vue'

type SocialMode = 'following' | 'followers'

const route = useRoute()
const router = useRouter()
const { t } = useI18n()
const userStore = useUserStore()

const userId = computed(() => userStore.user?.id ?? '')

function modeFromQuery(raw: unknown): SocialMode {
  return raw === 'followers' ? 'followers' : 'following'
}

const mode = ref<SocialMode>(modeFromQuery(route.query.view))
const searchOpen = ref(false)
const refreshToken = ref(0)

function setMode(value: string | number): void {
  const next: SocialMode = String(value) === 'followers' ? 'followers' : 'following'
  if (next === mode.value) return
  mode.value = next
  const query = { ...route.query }
  if (next === 'followers') query.view = 'followers'
  else delete query.view
  void router.replace({ query })
}

watch(
  () => route.query.view,
  (raw) => {
    const next = modeFromQuery(raw)
    if (next !== mode.value) mode.value = next
  },
)

function onUserChanged(): void {
  refreshToken.value += 1
}
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <Tabs :model-value="mode" @update:model-value="setMode">
        <TabsList class="w-fit">
          <TabsTrigger value="following">{{ t('social.following') }}</TabsTrigger>
          <TabsTrigger value="followers">{{ t('social.followers') }}</TabsTrigger>
        </TabsList>
      </Tabs>

      <Button variant="outline" size="sm" @click="searchOpen = true">
        <UserPlus class="size-3.5" />
        {{ t('social.searchUser') }}
      </Button>
    </div>

    <p class="text-[12.5px] text-muted-foreground">
      {{ mode === 'following' ? t('social.followingHint') : t('social.followersHint') }}
    </p>

    <FollowUserList
      v-if="userId"
      :user-id="userId"
      :mode="mode"
      :refresh-token="refreshToken"
    />

    <UserSearchDialog v-model:open="searchOpen" @changed="onUserChanged" />
  </div>
</template>
