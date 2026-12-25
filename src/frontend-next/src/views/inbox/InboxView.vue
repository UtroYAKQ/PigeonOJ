<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { MessagesSquare, Bell, Settings2, Megaphone } from '@lucide/vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import PageShell from '@/components/common/PageShell.vue'
import Chats from './Chats.vue'
import Notices from './Notices.vue'
import Preferences from './Preferences.vue'
import { counts } from './poll'
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const tabs = computed(() => [
  { value: 'events', icon: Bell, unread: counts.value?.interaction },
  { value: 'chat', icon: MessagesSquare, unread: counts.value?.private_message },
  { value: 'system', icon: Megaphone, unread: counts.value?.system },
  { value: 'settings', icon: Settings2, unread: 0 },
])
const tab = computed(() =>
  route.query.tab === 'chat' || route.query.tab === 'settings' || route.query.tab === 'system'
    ? route.query.tab
    : 'events',
)
function change(value: unknown) {
  void router.replace({ path: '/inbox', query: value === 'events' ? {} : { tab: String(value) } })
}
</script>
<template>
  <PageShell :title="t('inbox.title')" fill>
    <Tabs :model-value="tab" class="mb-4 overflow-x-auto" @update:model-value="change">
      <TabsList>
        <TabsTrigger v-for="item in tabs" :key="item.value" :value="item.value" class="relative">
          <component :is="item.icon" class="size-4" />{{ t(`inbox.${item.value}`) }}
          <span
            v-if="item.unread"
            class="pointer-events-none absolute right-0.5 top-0.5 size-1.5 rounded-full bg-destructive"
            ><span class="sr-only">{{ t('inbox.new') }}</span></span
          >
        </TabsTrigger>
      </TabsList>
    </Tabs>
    <Chats v-if="tab === 'chat'" />
    <Preferences v-else-if="tab === 'settings'" />
    <Notices v-else :key="tab" :system="tab === 'system'" />
  </PageShell>
</template>
