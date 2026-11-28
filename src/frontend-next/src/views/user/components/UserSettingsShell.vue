<script setup lang="ts">
/**
 * 用户设置外壳：页面标题取自路由 meta.titleKey。
 * 个人资料 / 安全设置 / 会话管理为并列设置子页，顶部提供返回个人主页与路由级 Tabs 导航。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ArrowLeft } from '@lucide/vue'

import PageShell from '@/components/common/PageShell.vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'

const route = useRoute()
const { t } = useI18n()

const title = computed(() => {
  const key = route.meta.titleKey
  return key ? t(String(key)) : t('nav.userSettings')
})

const active = computed(() => {
  if (route.name === 'user-security') return 'security'
  if (route.name === 'user-sessions') return 'sessions'

  return 'profile'
})
</script>

<template>
  <PageShell :title="title">
    <div class="mb-4 flex flex-wrap items-center gap-2">
      <RouterLink
        to="/user"
        class="inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-[12.5px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
      >
        <ArrowLeft class="size-3.5" />
        {{ t('user.home') }}
      </RouterLink>
      <Tabs :model-value="active">
        <TabsList class="w-fit max-w-full overflow-x-auto">
          <TabsTrigger value="profile" as-child class="px-3 text-[12.5px]">
            <RouterLink to="/user/profile">{{ t('user.profile') }}</RouterLink>
          </TabsTrigger>
          <TabsTrigger value="security" as-child class="px-3 text-[12.5px]">
            <RouterLink to="/user/security">{{ t('user.security') }}</RouterLink>
          </TabsTrigger>
          <TabsTrigger value="sessions" as-child class="px-3 text-[12.5px]">
            <RouterLink to="/user/sessions">{{ t('user.sessions') }}</RouterLink>
          </TabsTrigger>
        </TabsList>
      </Tabs>
    </div>
    <slot />
  </PageShell>
</template>