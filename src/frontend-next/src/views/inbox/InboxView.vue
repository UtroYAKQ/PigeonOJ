<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { MessagesSquare, Bell, Settings2, Megaphone } from '@lucide/vue'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import PageShell from '@/components/common/PageShell.vue'
import { counts } from './poll'
import Chats from './Chats.vue'
import Notices from './Notices.vue'
import Preferences from './Preferences.vue'
const { t } = useI18n()
const route = useRoute()
const router = useRouter()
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
        <TabsTrigger value="events"
          ><Bell class="size-4" />{{ t('inbox.events') }}
          <span v-if="counts?.interaction" class="text-primary">{{
            counts.interaction
          }}</span></TabsTrigger
        >
        <TabsTrigger value="chat"
          ><MessagesSquare class="size-4" />{{ t('inbox.chat') }}
          <span v-if="counts?.private_message" class="text-primary">{{
            counts.private_message
          }}</span></TabsTrigger
        >
        <TabsTrigger value="system">
          <Megaphone class="size-4" />{{ t('inbox.system') }}
          <span v-if="counts?.system" class="text-primary">{{ counts.system }}</span>
        </TabsTrigger>
        <TabsTrigger value="settings"
          ><Settings2 class="size-4" />{{ t('inbox.settings') }}</TabsTrigger
        >
      </TabsList>
    </Tabs>
    <Chats v-if="tab === 'chat'" />
    <Preferences v-else-if="tab === 'settings'" />
    <Notices v-else :key="tab" :system="tab === 'system'" />
  </PageShell>
</template>
