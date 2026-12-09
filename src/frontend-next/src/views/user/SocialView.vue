<script setup lang="ts">
/**
 * 个人中心「社交」tab（/user/social）：我的关注 / 我的粉丝切换。
 * 添加用户入口与列表都复用 FollowUserList。
 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'

import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useUserStore } from '@/stores/user'
import FollowUserList from './components/FollowUserList.vue'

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
</script>

<template>
  <div class="flex min-h-0 flex-1 flex-col gap-3">
    <Tabs :model-value="mode" @update:model-value="setMode">
      <TabsList class="w-fit">
        <TabsTrigger value="following">{{ t('social.following') }}</TabsTrigger>
        <TabsTrigger value="followers">{{ t('social.followers') }}</TabsTrigger>
      </TabsList>
    </Tabs>

    <FollowUserList v-if="userId" :user-id="userId" :mode="mode" />
  </div>
</template>