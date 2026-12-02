<script setup lang="ts">
/**
 * 用户设置外壳：页面标题取自路由 meta.titleKey。
 * 个人主页 / 个人资料 / 安全设置 / 会话管理是个人中心的下级路由，
 * 切换由左侧「个人中心」侧栏导航承担，此处不再放 Tabs。
 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'

import PageShell from '@/components/common/PageShell.vue'

const route = useRoute()
const { t } = useI18n()

const title = computed(() => {
  const key = route.meta.titleKey
  return key ? t(String(key)) : t('nav.userSettings')
})
</script>

<template>
  <PageShell :title="title">
    <slot />
  </PageShell>
</template>